import os
import shutil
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
    assert {"mise", "chezmoi", "fish", "zsh"} <= set(installed)
    assert (tmp_path / "config-dir").read_text().strip() == os.devnull
    assert bootstrap == (
        "mise bootstrap --from https://github.com/0xA3B/dotfiles.git "
        f"--from-dir {tmp_path}/.local/share/chezmoi --update --only user,tools,task --raw"
    )


@pytest.mark.usefixtures("require_chezmoi")
def test_bootstrap_clones_and_updates_the_chezmoi_source(tmp_path: Path) -> None:
    mise = shutil.which("mise")
    if mise is None:
        skip_unless_ci("mise is not on PATH")
    home = tmp_path / "home"
    checkout = home / ".local/share/chezmoi"
    origin = tmp_path / "origin"
    source = origin / "managed"
    source.mkdir(parents=True)
    for name in ("mise.toml", ".chezmoiroot"):
        shutil.copy(REPO / name, origin)
    (source / ".chezmoi.toml.tmpl").write_text('[data]\nfixture = "initialized"\n')
    (source / "dot_config/mise").mkdir(parents=True)
    (source / "run_before_environment.sh").write_text(
        '#!/bin/sh\necho "${REVISION-unset}" > "$HOME/before"\n'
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

    def git(*args: str) -> None:
        subprocess.run(  # noqa: S603
            ["git", *args],  # noqa: S607
            cwd=origin,
            env=env,
            check=True,
            capture_output=True,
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
        assert (home / ".example").read_text() == f"initialized {revision}\n"
        assert (home / "before").read_text() == "unset\n"
        assert (home / "after").read_text() == f"system manual {revision}\n"
