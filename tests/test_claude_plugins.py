"""Run the Claude plugin bootstrap through chezmoi with isolated config and state."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest
from support import REPO

pytestmark = pytest.mark.usefixtures("require_chezmoi")
SCRIPT = "run_onchange_after_70-claude-plugins.sh.tmpl"
SETTINGS = ".chezmoitemplates/claude/settings"


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Keep chezmoi and the plugin CLI away from both live accounts."""
    source = tmp_path / "source"
    (source / SETTINGS).mkdir(parents=True)
    shutil.copy(REPO / "managed" / SCRIPT, source)
    (tmp_path / "chezmoi.toml").write_text("[data]\nwork_machine = false\n")
    (tmp_path / "tmp").mkdir()
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "unrelated"))
    return tmp_path


@pytest.fixture
def home(machine: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Use example settings and a PATH without the real Claude CLI."""
    source = machine / "source"
    (source / SETTINGS / "core.jsonc").write_text(
        '{"extraKnownMarketplaces":{"demo":{"source":{"source":"github","repo":"test/demo"}}}}'
    )
    (source / SETTINGS / "personal.jsonc").write_text(
        '// Personal only\n{"model":"opus","enabledPlugins":{"a@demo":true,"b@demo":false}}'
    )
    tools = machine / "bin"
    tools.mkdir()
    for name in ("chezmoi", "jq"):
        executable = shutil.which(name)
        assert executable is not None
        (tools / name).symlink_to(executable)
    monkeypatch.setenv("PATH", f"{tools}:/usr/bin:/bin")
    return machine


def chezmoi(home: Path, command: str = "apply") -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [  # noqa: S607
            "chezmoi",
            "--source",
            str(home / "source"),
            "--destination",
            str(home),
            "--config",
            str(home / "chezmoi.toml"),
            "--persistent-state",
            str(home / "state"),
            command,
        ],
        cwd=home,
        capture_output=True,
        check=False,
        text=True,
    )


@pytest.fixture
def claude(home: Path) -> Path:
    """Record CLI writes and report a user install with a real cache path."""
    script = home / "bin/claude"
    script.write_text(r"""#!/bin/sh
set -eu
config=${CLAUDE_CONFIG_DIR:-$HOME/.claude}
case "$*" in
  'plugin marketplace list --json')
    if test -f "$HOME/registered"; then
      cat "$HOME/registered"
    else
      echo '[]'
    fi ;;
  'plugin marketplace add '*|'plugin marketplace update '*)
    cat >/dev/null
    printf '%s\n' "${CLAUDE_CONFIG_DIR-unset}" "$PWD" > "$HOME/registration"
    echo "$*" >> "$HOME/commands"
    echo '[{"name":"demo","source":"github","repo":"test/demo"}]' > "$HOME/registered" ;;
  'plugin install '*)
    cat >/dev/null
    echo "$config $*" >> "$HOME/commands"
    test ! -f "$HOME/install-error" || exit 1
    echo "$3" >> "$HOME/installed"
    test -f "$HOME/missing" || mkdir -p "$config/cache/$3" ;;
  'plugin list --json')
    jq -Rn --arg dir "$config/cache" \
      '[[inputs] | unique[] | {id:.,scope:"user",installPath:($dir + "/" + .)}]
       + [{id:"a@demo",scope:"project",installPath:"/"}]' < "$HOME/installed" ;;
  *) exit 2 ;;
esac
""")
    script.chmod(0o755)
    return home / "commands"


@pytest.mark.parametrize("account", [".claude", ".claude-personal"])
def test_installs_only_enabled_plugins_for_the_personal_account(
    home: Path, claude: Path, account: str
) -> None:
    if account == ".claude-personal":
        (home / "chezmoi.toml").write_text("[data]\nwork_machine = true\n")
    diff = chezmoi(home, "diff")
    assert "70-claude-plugins.sh" in diff.stdout, diff.stderr
    assert not claude.exists()
    result = chezmoi(home)
    assert result.returncode == 0, result.stderr
    register, install = claude.read_text().splitlines()
    assert register == "plugin marketplace add --scope local test/demo"
    config, scratch = (home / "registration").read_text().splitlines()
    assert config == ("unset" if account == ".claude" else str(home / account))
    assert Path(scratch).parent == home / "tmp"
    assert not Path(scratch).exists()
    assert install == f"{home / account} plugin install a@demo"


def test_renders_the_managed_settings_without_a_live_claude_account(
    home: Path, claude: Path
) -> None:
    for name in (".chezmoidata", ".chezmoitemplates"):
        shutil.copytree(REPO / "managed" / name, home / "source" / name, dirs_exist_ok=True)
    result = chezmoi(home)
    assert result.returncode == 0, result.stderr
    assert "plugin install " in claude.read_text()


def test_skips_until_claude_is_available(home: Path, claude: Path) -> None:
    executable = home / "bin/claude"
    executable.chmod(0o644)
    result = chezmoi(home)
    assert result.returncode == 0, result.stderr
    assert "claude not found" in result.stderr
    assert not claude.exists()
    executable.chmod(0o755)
    result = chezmoi(home)
    assert result.returncode == 0, result.stderr
    assert "plugin install a@demo" in claude.read_text()


def test_refreshes_registered_marketplace_only_when_plugin_inputs_change(
    home: Path, claude: Path
) -> None:
    result = chezmoi(home)
    assert result.returncode == 0, result.stderr
    claude.write_text("")
    personal = home / "source" / SETTINGS / "personal.jsonc"
    personal.write_text(personal.read_text().replace("opus", "sonnet"))
    assert chezmoi(home).returncode == 0
    assert not claude.read_text()

    # A marketplace setting changes the hash even when its name and repo stay the same.
    core = home / "source" / SETTINGS / "core.jsonc"
    core.write_text(core.read_text().replace('"demo":{', '"demo":{"autoUpdate":true,'))
    assert chezmoi(home).returncode == 0
    assert "plugin marketplace update demo" in claude.read_text()
    claude.write_text("")

    personal.write_text(personal.read_text().replace("false", "true"))
    result = chezmoi(home)
    assert result.returncode == 0, result.stderr
    assert claude.read_text().splitlines() == [
        "plugin marketplace update demo",
        f"{home / '.claude'} plugin install a@demo",
        f"{home / '.claude'} plugin install b@demo",
    ]


@pytest.mark.parametrize("cache_state", ["missing", "file"])
def test_retries_when_a_successful_install_leaves_no_cache_directory(
    home: Path, claude: Path, cache_state: str
) -> None:
    # "Fail if the install path of an enabled plugin is still missing after the install."
    missing = home / "missing"
    missing.touch()
    path = home / ".claude/cache/a@demo"
    if cache_state == "file":
        path.parent.mkdir(parents=True)
        path.touch()
    result = chezmoi(home)
    assert result.returncode != 0
    assert "a@demo" in result.stderr

    missing.unlink()
    path.unlink(missing_ok=True)
    result = chezmoi(home)
    assert result.returncode == 0, result.stderr
    assert path.is_dir()
    assert "plugin marketplace update demo" in claude.read_text()


@pytest.mark.parametrize(
    ("source", "registered"),
    [
        ("github", {"repo": "other/demo"}),
        ("github", {"source": "directory"}),
        ("git", {"repo": "test/demo"}),
    ],
    ids=["different-repository", "no-repository", "unsupported-source"],
)
def test_refuses_an_unexpected_marketplace_source(
    home: Path, claude: Path, source: str, registered: dict[str, str]
) -> None:
    (home / "registered").write_text(json.dumps([{"name": "demo", **registered}]))
    core = home / "source" / SETTINGS / "core.jsonc"
    core.write_text(core.read_text().replace("github", source))
    result = chezmoi(home)
    assert result.returncode != 0
    assert "demo" in result.stderr
    assert not claude.exists()


@pytest.mark.usefixtures("claude")
def test_failed_install_fails_apply_even_with_a_previous_install(home: Path) -> None:
    assert chezmoi(home).returncode == 0
    (home / "install-error").touch()
    (home / "state").rename(home / "old-state")
    assert chezmoi(home).returncode != 0


@pytest.mark.skipif(
    os.environ.get("TEST_CLAUDE_PLUGINS") != "1",
    reason="set TEST_CLAUDE_PLUGINS=1 to download the configured plugins with Claude Code",
)
def test_real_claude_repairs_an_empty_cache_and_keeps_marketplace_updates_enabled(
    machine: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the actual marketplace and CLI in a disposable account."""
    source = machine / "source"
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    (machine / ".claude.json").write_text("{}\n")
    (machine / "tools").symlink_to(REPO / "tools")
    for directory in (".chezmoidata", ".chezmoitemplates", "private_dot_claude"):
        shutil.copytree(REPO / "managed" / directory, source / directory, dirs_exist_ok=True)
    shutil.copy(REPO / "managed/.chezmoiignore.tmpl", source)
    cache = machine / ".claude/plugins/cache"
    for attempt in ("fresh", "repair"):
        if attempt == "repair":
            # Keep Claude's install records but simulate a first apply with no cache.
            cache.rename(machine / "old-cache")
            (machine / "state").rename(machine / "old-state")
        result = chezmoi(machine)
        assert result.returncode == 0, result.stderr
        settings = json.loads((machine / ".claude/settings.json").read_text())
        assert settings["extraKnownMarketplaces"]["0xa3b-marketplace"]["autoUpdate"]
        assert not (machine / ".claude/.claude.json").exists()
        listing = subprocess.run(
            ["claude", "plugin", "list", "--json"],  # noqa: S607
            cwd=machine,
            check=True,
            capture_output=True,
            text=True,
        )
        paths = {
            item["id"]: Path(item["installPath"])
            for item in json.loads(listing.stdout)
            if item["scope"] == "user" and item.get("installPath")
        }
        for plugin, enabled in settings["enabledPlugins"].items():
            if enabled:
                assert any(paths[plugin].iterdir()), plugin
        # Claude may normalize unrelated settings on first install. A second apply must
        # reconcile them without triggering another install.
        diff = chezmoi(machine, "diff")
        assert diff.returncode == 0, diff.stderr
        assert "70-claude-plugins.sh" not in diff.stdout
        result = chezmoi(machine)
        assert result.returncode == 0, result.stderr
        clean = chezmoi(machine, "diff")
        assert clean.returncode == 0, clean.stderr
        assert not clean.stdout
