import json
import os
import shutil
import stat
import subprocess
import tomllib
from pathlib import Path

import pytest
from support import REPO, skip_unless_ci


@pytest.mark.parametrize(
    ("config_dir", "installed", "keep_cache"),
    [
        pytest.param(os.devnull, '[{"name":"uv"},{"name":"python"}]', False, id="bootstrap-python"),
        pytest.param(os.devnull, '[{"name":"uv"}]', True, id="bootstrap-other-tool"),
        pytest.param(None, '[{"name":"python"}]', True, id="regular-install"),
    ],
)
def test_bootstrap_python_cache_cleanup(
    tmp_path: Path, config_dir: str | None, installed: str, *, keep_cache: bool
) -> None:
    cache = tmp_path / "cache dir"
    info = cache / "virtualenv/py_info"
    info.mkdir(parents=True)
    (info / "stale").touch()
    sibling = cache / "virtualenv/other"
    sibling.touch()
    env = {
        "HOME": str(tmp_path),
        "XDG_CACHE_HOME": str(cache),
        "MISE_INSTALLED_TOOLS": installed,
        "PATH": "/usr/bin:/bin",
    }
    if config_dir is not None:
        env["MISE_CONFIG_DIR"] = config_dir
    hook = tomllib.loads((REPO / "mise.toml").read_text())["hooks"]["postinstall"]

    subprocess.run(["/bin/sh", "-c", hook], env=env, cwd=tmp_path, check=True)  # noqa: S603

    assert (info / "stale").exists() is keep_cache
    assert sibling.exists()


def test_bootstrap_installs_both_shells_before_mise_and_stops_on_failure(tmp_path: Path) -> None:
    """Both login shell choices must exist before mise runs the user phase."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    # Keep the installer away from the real Homebrew prefix and expose only stubs.
    installer = (REPO / "bootstrap.sh").read_text().replace("/opt/homebrew", str(tmp_path))
    for name, body in {
        "uname": 'case "$1" in -s) echo Darwin ;; -m) echo arm64 ;; esac',
        "brew": """
case "$1" in
  list) exit 1 ;;
  install) echo "$2" >> "$HOME/calls" ;;
esac
""",
        "mise": """
echo "mise $*" >> "$HOME/calls"
echo "$MISE_CONFIG_DIR" > "$HOME/config-dir"
exit 17
""",
    }.items():
        stub = bin_dir / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)

    result = subprocess.run(  # noqa: S603
        ["/bin/bash", "-c", installer],
        cwd=tmp_path,
        env={"PATH": str(bin_dir), "HOME": str(tmp_path)},
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 17, result.stderr
    *installed, bootstrap = (tmp_path / "calls").read_text().splitlines()
    assert {"mise", "fish", "zsh"} <= set(installed)
    assert (tmp_path / "config-dir").read_text().strip() == os.devnull
    assert bootstrap == (
        "mise bootstrap --from https://github.com/0xA3B/dotfiles.git "
        f"--from-dir {tmp_path}/.local/share/chezmoi --update --only user,tools,task --raw"
    )


@pytest.mark.usefixtures("require_chezmoi")
@pytest.mark.parametrize("secondary", [False, True], ids=["primary", "private"])
def test_bootstrap_clones_and_updates_the_chezmoi_source(
    tmp_path: Path, *, secondary: bool
) -> None:
    mise = shutil.which("mise")
    if mise is None:
        skip_unless_ci("mise is not on PATH")
    home = tmp_path / "home"
    stale = home / ".claude-personal/settings.json"
    stale.parent.mkdir(parents=True)
    stale.write_text("{}")
    checkout = home / (".local/share/chezmoi" if secondary else "custom-checkout")
    location = "" if secondary else f'sourceDir = "{checkout}"\n'
    if location:
        config = home / ".config/chezmoi/chezmoi.toml"
        config.parent.mkdir(parents=True)
        config.write_text(location)
    origin = tmp_path / "origin"
    source = origin / "managed"
    source.mkdir(parents=True)
    for name in ("mise.toml", ".chezmoiroot"):
        shutil.copy(REPO / name, origin)
    (source / "dot_local/bin").mkdir(parents=True)
    shutil.copy(REPO / "managed/dot_local/bin/executable_dotfiles", source / "dot_local/bin")
    private = tmp_path / "private-origin"
    private.mkdir()
    (private / "dot_secondary").write_text("private")
    url = "git@github.com:example/private.git" if secondary else ""
    (source / ".chezmoi.toml.tmpl").write_text(
        f'{location}[data]\nfixture = "initialized"\n[data.dotfiles_sources]\nprivate = "{url}"\n'
    )
    if secondary:
        shutil.copytree(REPO / "managed/private_dot_ssh", source / "private_dot_ssh")
        (source / "private_dot_ssh/config.tmpl").write_text("Host github.com")
        (source / "dot_guard.tmpl").write_text(
            '{{ if not (stat (joinPath .chezmoi.sourceDir ".." "managed-private" ".git")) }}'
            '{{ fail "secondary missing during primary apply" }}{{ end }}ready'
        )
    (source / "dot_config/mise").mkdir(parents=True)
    (source / "run_before_environment.sh").write_text(
        '#!/bin/sh\necho "${REVISION-unset}" > "$HOME/before"\n'
    )
    (source / "private_dot_codex").mkdir()
    (source / "private_dot_codex/config.toml.tmpl").write_text(
        '{{ if stat (joinPath .chezmoi.homeDir "after") }}ready{{ else }}missing{{ end }}'
    )
    (source / "run_after_probe.sh").write_text(
        '#!/bin/sh\nmise exec -- probe-shim > "$HOME/after"\n'
    )
    shim = home / ".local/share/mise/shims/probe-shim"
    shim.parent.mkdir(parents=True)
    shim.write_text('#!/bin/sh\necho "$UV_PYTHON_PREFERENCE $UV_PYTHON_DOWNLOADS $REVISION"\n')
    shim.chmod(0o755)

    env = {
        "HOME": str(home),
        "PATH": os.environ["PATH"],
        "GIT_CONFIG_GLOBAL": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_ALLOW_PROTOCOL": "file",
        "MISE_CEILING_PATHS": str(tmp_path),
        "MISE_CONFIG_DIR": os.devnull,
        "MISE_OFFLINE": "1",
        "MISE_AUTO_INSTALL": "false",
    }

    if secondary:
        # Route the SSH URL to a local fixture. Only file transfers are allowed.
        env.update(
            GIT_CONFIG_COUNT="1",
            GIT_CONFIG_KEY_0=f"url.{private.as_uri()}.insteadOf",
            GIT_CONFIG_VALUE_0=url,
        )

    def git(*args: str) -> None:
        subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            cwd=origin,
            env=env,
            check=True,
            capture_output=True,
        )

    git("-C", str(private), "init", "--quiet")
    git("-C", str(private), "add", ".")
    git(
        "-C",
        str(private),
        "-c",
        "user.name=T",
        "-c",
        "user.email=t@example.invalid",
        "commit",
        "-qm",
        "base",
    )
    git("init", "--quiet")
    for revision in ("first", "second"):
        (source / "dot_example.tmpl").write_text("{{ .fixture }} " + revision + "\n")
        (source / "dot_config/mise/config.toml").write_text(f'[env]\nREVISION = "{revision}"\n')
        git("add", ".")
        git("-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", revision)

        # Exercise the checkout and task without changing the login shell or installing tools.
        result = subprocess.run(  # noqa: S603
            [
                mise,
                "bootstrap",
                "--from",
                origin.as_uri(),
                "--from-dir",
                str(checkout),
                "--update",
                "--only",
                "task",
                "--raw",
            ],
            cwd=home,
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

        assert result.returncode == 0, result.stderr
        if secondary:
            assert (home / ".guard").read_text() == "ready"
            assert (home / ".secondary").read_text() == "private"
        else:
            assert not (checkout / "managed-private").exists()
        assert (home / ".codex/config.toml").read_text() == "ready"
        assert (home / ".example").read_text() == f"initialized {revision}\n"
        assert (home / "before").read_text() == "unset\n"
        assert (home / "after").read_text() == f"system manual {revision}\n"


def test_linux_bootstrap_installs_native_packages_before_shell(tmp_path: Path) -> None:
    release = tmp_path / "os-release"
    release.write_text("ID=ubuntu\n")
    script = (REPO / "bootstrap.sh").read_text().replace("/etc/os-release", f'"{release}"')
    for name, body in {
        "uname": "echo Linux",
        "sudo": 'echo "$*" >> "$HOME/calls"',
        "mise": 'echo "${MISE_ENV-} $*" >> "$HOME/calls"; exit 17',
    }.items():
        stub = tmp_path / name
        stub.write_text(f"#!/bin/sh\n{body}\n")
        stub.chmod(0o755)
    result = subprocess.run(  # noqa: S603
        ["/bin/sh", "-c", script],
        env={"HOME": str(tmp_path), "PATH": str(tmp_path), "WSL_DISTRO_NAME": "Ubuntu"},
        check=False,
    )
    assert result.returncode == 17
    update, install, bootstrap = (tmp_path / "calls").read_text().splitlines()
    assert update == "apt-get update"
    assert "apt-get install" in install
    assert "git" in install
    assert "--only packages,user,tools,task" in bootstrap
    assert bootstrap.startswith("keyring bootstrap ")


@pytest.mark.usefixtures("require_chezmoi")
def test_apply_ignores_group_writable_session_umask(tmp_path: Path) -> None:
    home = tmp_path / "home"
    home.mkdir()
    source = tmp_path / "source"
    source.mkdir()
    shutil.copy(REPO / "managed/.chezmoi.toml.tmpl", source)
    (source / "dot_example").write_text("example\n")
    env = os.environ | {"HOME": str(home), "XDG_CONFIG_HOME": str(home / ".config")}
    command = ["chezmoi", "--source", str(source), "--destination", str(home)]
    subprocess.run(  # noqa: S603
        [*command, "init", "--promptDefaults", "--promptBool", "Is this a work machine?=false"],
        env=env,
        check=True,
    )

    # An SSH session can inherit 0002 even when the login shell normally uses 0022.
    subprocess.run([*command, "apply"], env=env, umask=0o002, check=True)  # noqa: S603
    assert stat.S_IMODE((home / ".example").stat().st_mode) == 0o644


@pytest.mark.usefixtures("require_chezmoi")
@pytest.mark.parametrize(
    ("work_machine", "expected"),
    [
        (False, {"private": "git@example.invalid:private"}),
        (True, {"work": "git@example.invalid:work"}),
    ],
    ids=["personal", "work"],
)
def test_init_prompts_for_machine_source_and_preserves_extra_sources(
    tmp_path: Path, *, work_machine: bool, expected: dict[str, str]
) -> None:
    source = tmp_path / "source"
    source.mkdir()
    shutil.copy(REPO / "managed/.chezmoi.toml.tmpl", source)
    config = tmp_path / "config.toml"
    command = [
        "chezmoi",
        "--source",
        str(source),
        "--config",
        str(config),
        "init",
        "--promptDefaults",
        "--force",
    ]
    answers = [
        "--promptBool",
        f"Is this a work machine?={str(work_machine).lower()}",
        "--promptString",
        "Work Git name=Test",
        "--promptString",
        "Work Git email=test@example.invalid",
        "--promptString",
        "Private dotfiles source Git URL (empty for none)=git@example.invalid:private",
        "--promptString",
        "Work dotfiles source Git URL (empty for none)=git@example.invalid:work",
    ]
    env = os.environ | {"HOME": str(tmp_path)}
    subprocess.run([*command, *answers], env=env, check=True)  # noqa: S603
    assert tomllib.loads(config.read_text())["data"]["dotfiles_sources"] == expected

    with config.open("a") as stream:
        stream.write('alpha = "git@example.invalid:alpha"\nold = ""\n')
    subprocess.run(command, env=env, check=True)  # noqa: S603
    assert tomllib.loads(config.read_text())["data"]["dotfiles_sources"] == {
        **expected,
        "alpha": "git@example.invalid:alpha",
        "old": "",
    }


@pytest.mark.usefixtures("require_chezmoi")
@pytest.mark.parametrize(
    ("platform", "kernel", "headless", "server"),
    [
        pytest.param("darwin", "", False, False, id="mac"),
        pytest.param("linux", "generic", False, False, id="linux"),
        pytest.param("linux", "generic", True, True, id="server"),
        pytest.param("linux", "microsoft-standard-WSL2", True, True, id="wsl"),
        pytest.param("linux", "Microsoft", False, False, id="wsl-desktop"),
    ],
)
def test_platform_targets(
    tmp_path: Path, platform: str, kernel: str, *, headless: bool, server: bool
) -> None:
    """Inspect real targets without running actions or fetching externals."""
    source = tmp_path / "source"
    home = tmp_path / "home"
    home.mkdir()
    shutil.copytree(REPO / "managed", source, ignore=shutil.ignore_patterns(".chezmoiexternal*"))
    # init reads machine facts before --override-data applies to the destination.
    template = source / ".chezmoi.toml.tmpl"
    template.write_text(
        template.read_text()
        .replace(".chezmoi.kernel.osrelease", json.dumps(kernel))
        .replace(".chezmoi.os ", f'"{platform}" ')
    )
    for command, output in (
        ("wslpath", "//wsl.localhost/Ubuntu/home/test"),
        ("ssh.exe", "stub"),
        ("op-ssh-sign-wsl.exe", "stub"),
    ):
        path = tmp_path / command
        path.write_text(f"#!/bin/sh\necho {output}\n")
        path.chmod(0o755)
    env = os.environ | {"HOME": str(home), "PATH": f"{tmp_path}:{os.environ['PATH']}"}
    config = tmp_path / "config.toml"

    def chezmoi(*args: str) -> str:
        return subprocess.run(  # noqa: S603
            [  # noqa: S607
                "chezmoi",
                "--config",
                str(config),
                "--source",
                str(source),
                "--destination",
                str(home),
                "--persistent-state",
                str(tmp_path / "state"),
                "--override-data",
                json.dumps({"chezmoi": {"os": platform, "kernel": {"osrelease": kernel}}}),
                *args,
            ],
            check=True,
            env=env,
            stdout=subprocess.PIPE,
            text=True,
        ).stdout

    chezmoi(
        "init",
        "--promptDefaults",
        "--promptBool",
        "Is this a work machine?=false",
        "--promptBool",
        f"Skip desktop applications and settings?={str(headless).lower()}",
        "--promptBool",
        f"Install server monitoring tools?={str(server).lower()}",
    )
    data = tomllib.loads(config.read_text())["data"]
    wsl = "microsoft" in kernel.lower()
    assert data["wsl"] is wsl
    assert data["headless"] is headless
    assert data["server"] is server
    assert data["dotfiles_sources"] == {"private": ""}
    if wsl:
        # A later init in a remote session can have no Windows tools on PATH.
        for name in ("ssh.exe", "op-ssh-sign-wsl.exe"):
            (tmp_path / name).unlink()
        (tmp_path / "wslpath").write_text("#!/bin/sh\nexit 1\n")
        env["PATH"] = os.pathsep.join(
            entry for entry in env["PATH"].split(os.pathsep) if not entry.startswith("/mnt/")
        )
        chezmoi("init", "--promptDefaults", "--force")
        refreshed = tomllib.loads(config.read_text())["data"]
        assert refreshed["windows_ssh"] == str(tmp_path / "ssh.exe")
        assert refreshed["windows_signer"] == str(tmp_path / "op-ssh-sign-wsl.exe")
    targets = set(chezmoi("managed").splitlines())
    assert (".config/zed/settings.json" in targets) is not headless
    assert (".config/ghostty/config" in targets) is not headless
    assert ("40-install-vscode-extensions.sh" in targets) is (platform == "darwin" and not headless)
    assert ("10-brew-bundle.sh" in targets) is (platform == "darwin")
    assert (".config/homebrew/Brewfile.remove" in targets) is (platform == "darwin")
    assert (".local/bin/remove-brew-duplicates" in targets) is (platform == "darwin")
    assert ("Library" in targets) is (platform == "darwin" and not headless)
    assert (".bashrc" in targets) is (platform == "darwin")
    assert "20-mise-install.sh" in targets
    assert (".config/systemd/user/default.target.wants/pnpm-locks.service" in targets) is (
        platform == "linux"
    )
    for name in ("update-all.timer", "update-all.service"):
        assert (f".config/systemd/user/{name}" in targets) is (platform == "linux")
    assert (".config/systemd/user/timers.target.wants/update-all.timer" in targets) is (
        platform == "linux"
    )
    assert ("55-load-update-timer.sh" in targets) is (platform == "linux")
    assert (".local/bin/keyring-unlock" in targets) is (platform == "linux")
    assert (".local/bin/gh-login" in targets) is (platform == "linux")
    assert (".local/libexec/gh-clipboard/xclip" in targets) is wsl
    git = chezmoi("cat", str(home / ".gitconfig-personal"))
    assert ("op-ssh-sign-wsl.exe" in git) is wsl
    global_git = chezmoi("cat", str(home / ".gitconfig"))
    assert ("ssh.exe" in global_git) is wsl
    if wsl:
        (home / ".gitconfig").write_text(global_git)
        launcher = home / ".local/libexec/git-ssh-wsl.sh"
        launcher.parent.mkdir(parents=True)
        launcher.write_text(chezmoi("cat", str(launcher)))
        launcher.chmod(0o755)
        for name in ("ssh.exe", "ssh"):
            path = tmp_path / name
            path.write_text(f'#!/bin/sh\necho "{name} $*" >&2\nexit 1\n')
            path.chmod(0o755)
        for host, expected in (("github.com", "ssh.exe"), ("server.invalid", "ssh")):
            result = subprocess.run(  # noqa: S603
                ["git", "ls-remote", f"git@{host}:fixture/repo.git"],  # noqa: S607
                cwd=home,
                env={"HOME": str(home), "PATH": env["PATH"], "GIT_CONFIG_NOSYSTEM": "1"},
                capture_output=True,
                text=True,
                check=False,
            )
            assert result.stderr.startswith(f"{expected} ")
            assert ("github-personal.pub" in result.stderr) is (host == "github.com")
    assert ("/Applications/" in git) is (platform == "darwin")
    if platform == "darwin":
        brewfile = chezmoi("cat", str(home / ".config/homebrew/Brewfile"))
        for cask in ("1password-cli", "codex", "claude-code@latest", "antigravity-cli"):
            assert f'cask "{cask}"' not in brewfile
        assert 'cask "1password"' in brewfile
        assert 'cask "claude"' in brewfile
    shared = tomllib.loads(chezmoi("cat", str(home / ".config/mise/config.toml")))
    assert shared["tools"]["1password-cli"] == "latest"
    assert shared["settings"]["minimum_release_age"] == "3d"
    local = home / ".local/bin"
    local.mkdir(parents=True, exist_ok=True)
    for name in ("codex", "claude", "agy"):
        (local / name).touch(mode=0o755)
    agents = home / ".config/mise/conf.d/agents.toml"
    personal = tomllib.loads(chezmoi("cat", str(agents)))
    for tool in ("codex", "claude-code", "agy"):
        assert personal["tools"][tool] == "latest"
    assert personal["env"]["AGY_CLI_DISABLE_AUTO_UPDATE"] == "true"
    monitor = chezmoi("cat", str(home / ".config/mise/conf.d/server.toml"))
    assert ("btop" in monitor) is server
    config.write_text("[data]\nwork_machine = true\n")
    work = tomllib.loads(chezmoi("cat", str(agents)))
    assert "agy" not in work["tools"]
    assert "AGY_CLI_DISABLE_AUTO_UPDATE" not in work.get("env", {})
    for tool in ("codex", "claude-code"):
        assert (tool in work["tools"]) is (platform == "darwin")
