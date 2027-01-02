"""Exercise the login session used by headless Linux clients."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from support import REPO, load_script, skip_unless_ci

MANAGED = REPO / "managed"


@pytest.mark.parametrize("shell", ["fish", "zsh"])
def test_remote_shell_finds_user_bus(tmp_path: Path, shell: str) -> None:
    binary = shutil.which(shell)
    if binary is None:
        pytest.skip(f"{shell} unavailable")
    runtime = Path("/run/user") / str(os.getuid())
    if not (runtime / "bus").is_socket():
        pytest.skip("no systemd user bus")
    script = MANAGED / f"dot_config/{shell}/conf.d/10-env.{shell}"
    command = f'source "{script}"; printenv XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS'
    result = subprocess.run(  # noqa: S603
        [binary, "--no-config" if shell == "fish" else "-f", "-c", command],
        env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.stdout.splitlines() == [str(runtime), f"unix:path={runtime}/bus"]


def install_command(name: str, directory: Path) -> Path:
    target = directory / name
    shutil.copyfile(MANAGED / f"dot_local/bin/executable_{name}", target)
    target.chmod(0o755)
    return target


def stub(directory: Path, name: str, body: str) -> None:
    path = directory / name
    path.write_text(f"#!/bin/sh\nset -eu\n{body}\n")
    path.chmod(0o755)


@pytest.mark.skipif(sys.platform == "linux", reason="Requires a non-Linux host")
def test_keyring_unlock_rejects_unsupported_platform() -> None:
    with pytest.raises(SystemExit, match="requires Linux"):
        load_script("keyring-unlock").main()


@pytest.mark.skipif(not sys.platform.startswith("linux"), reason="Linux keyring")
def test_login_keyring_on_private_bus(tmp_path: Path) -> None:
    """Create a collection, restart the daemon and unlock the same encrypted collection."""
    for tool in ("dbus-run-session", "gnome-keyring-daemon", "secret-tool", "gdbus"):
        if shutil.which(tool) is None:
            skip_unless_ci(f"{tool} unavailable")
    unlock = install_command("keyring-unlock", tmp_path)
    with tempfile.TemporaryDirectory(prefix="keyring-") as runtime:
        result = subprocess.run(
            [  # noqa: S607
                "dbus-run-session",
                "--",
                "bash",
                "-c",
                """
set -eu
start_daemon() {
  gnome-keyring-daemon --foreground --components=secrets \\
    --control-directory="$XDG_RUNTIME_DIR/keyring" >/dev/null &
  pid=$!
  trap 'kill "$pid"' EXIT
  gdbus wait --session --timeout=5 org.freedesktop.secrets
}
start_daemon
if printf '\\n' | "$UNLOCK"; then exit 11; fi
if printf 'test-only\\nother\\n' | "$UNLOCK"; then exit 12; fi
test ! -e "$HOME/.local/share/keyrings/login.keyring"
printf 'test-only\\ntest-only\\n' | "$UNLOCK"
printf fixture | secret-tool store --label='Isolated test' probe example
kill "$pid"
wait "$pid" || :
start_daemon
if printf 'wrong\\n' | "$UNLOCK"; then exit 13; fi
printf 'test-only\\n' | "$UNLOCK"
"$UNLOCK" </dev/null
test "$(secret-tool lookup probe example)" = fixture
""",
            ],
            env={
                "HOME": str(tmp_path),
                "XDG_RUNTIME_DIR": runtime,
                "UNLOCK": str(unlock),
                "PATH": "/usr/bin:/bin",
            },
            timeout=20,
            capture_output=True,
            text=True,
            check=False,
        )
    assert result.returncode == 0, result.stderr
    assert "test-only" not in result.stdout + result.stderr


def test_wsl_login_keeps_browser_and_copies_code_to_windows(tmp_path: Path) -> None:
    login = install_command("gh-login", tmp_path)
    stub(tmp_path, "keyring-unlock", "exit 0")
    stub(tmp_path, "clip.exe", 'cat > "$HOME/copied"')
    stub(
        tmp_path,
        "gh",
        """case "$*" in
      "config get browser") echo '/custom/browser' ;;
      "auth login --hostname github.com --git-protocol ssh --skip-ssh-key --web --clipboard")
        test -z "${GH_BROWSER:-}"
        printf 'fixture' | xclip -in -selection clipboard ;;
      *) exit 1 ;;
    esac""",
    )
    shutil.copytree(
        MANAGED / "dot_local/libexec/gh-clipboard", tmp_path / ".local/libexec/gh-clipboard"
    )
    adapter = tmp_path / ".local/libexec/gh-clipboard/executable_xclip"
    adapter.rename(adapter.with_name("xclip")).chmod(0o755)
    subprocess.run(  # noqa: S603
        [login],
        env={
            "HOME": str(tmp_path),
            "PATH": f"{tmp_path}:/usr/bin:/bin",
            # T3 starts a clean environment without WSL_DISTRO_NAME.
        },
        check=True,
    )
    assert (tmp_path / "copied").read_text() == "fixture"


def test_login_stops_if_keyring_is_locked(tmp_path: Path) -> None:
    login = install_command("gh-login", tmp_path)
    stub(tmp_path, "keyring-unlock", "exit 1")
    stub(tmp_path, "gh", 'touch "$HOME/contacted"')
    result = subprocess.run(  # noqa: S603
        [login],
        env={"HOME": str(tmp_path), "PATH": f"{tmp_path}:/usr/bin:/bin"},
        check=False,
    )
    assert result.returncode != 0
    assert not (tmp_path / "contacted").exists()


def test_wsl_login_falls_back_to_windows_browser(tmp_path: Path) -> None:
    login = install_command("gh-login", tmp_path)
    adapter = tmp_path / ".local/libexec/gh-clipboard"
    adapter.mkdir(parents=True)
    stub(adapter, "xclip", "exit 1")
    stub(tmp_path, "keyring-unlock", "exit 0")
    stub(tmp_path, "rundll32.exe", "exit 1")
    stub(
        tmp_path,
        "gh",
        """if [ "$1" = config ]; then exit 0; fi
    printf '%s' "${GH_BROWSER:-}" """,
    )
    result = subprocess.run(  # noqa: S603
        [login],
        env={"HOME": str(tmp_path), "PATH": f"{tmp_path}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout == "rundll32.exe url.dll,FileProtocolHandler"


@pytest.mark.parametrize("shell", ["fish", "zsh"])
def test_shell_preserves_virtualenv_before_shims(tmp_path: Path, shell: str) -> None:
    binary = shutil.which(shell)
    if binary is None:
        pytest.skip(f"{shell} unavailable")
    shims = tmp_path / ".local/share/mise/shims"
    venv = tmp_path / "venv/bin"
    for directory in (shims, venv):
        directory.mkdir(parents=True)
        stub(directory, "python", f"echo {directory.name}")
    script = MANAGED / f"dot_config/{shell}/conf.d/10-env.{shell}"
    result = subprocess.run(  # noqa: S603
        [binary, "--no-config" if shell == "fish" else "-f", "-c", f'source "{script}"; python'],
        env={"HOME": str(tmp_path), "PATH": f"{venv}:{shims}:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=True,
    )
    assert result.stdout.strip() == "bin"
