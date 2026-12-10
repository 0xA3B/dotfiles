import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Protocol

import pytest
from support import load_script, skip_unless_ci

tmx = load_script("tmx")


class TmuxCommand(Protocol):
    """The tmux_server fixture's command runner."""

    def __call__(self, *args: str) -> subprocess.CompletedProcess[str]:
        """Run tmux against the isolated test server and capture its text output."""
        ...


@pytest.fixture
def tmux_server(monkeypatch: pytest.MonkeyPatch) -> Iterator[TmuxCommand]:
    binary = shutil.which("tmux")
    if binary is None:
        skip_unless_ci("tmux is required for session integration tests")
    run = subprocess.run
    # tmp_path is too long for a Unix socket path. A private socket and config also
    # isolate the server from personal sessions.
    with tempfile.TemporaryDirectory(prefix="tmx-") as scratch:
        server_socket = Path(scratch) / "socket"
        # tmux exits 0 even when it cannot create its socket, so probe the bind directly.
        # Sandboxes such as Claude Code's deny Unix socket binds.
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.bind(str(server_socket))
        except PermissionError as error:
            skip_unless_ci(f"cannot create tmux socket {server_socket}: {error}")
        server_socket.unlink()
        config = Path(scratch) / "tmux.conf"
        config.write_text("set -g default-shell /bin/sh\nset -g default-command 'sleep 60'\n")
        prefix = [binary, "-S", str(server_socket), "-f", str(config)]

        def command(*args: str) -> subprocess.CompletedProcess[str]:
            return run([*prefix, *args], capture_output=True, text=True, check=False)

        def isolated_run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
            assert args[0] == "tmux"
            return run([*prefix, *args[1:]], **kwargs)

        monkeypatch.setattr(subprocess, "run", isolated_run)
        monkeypatch.delenv("TMUX", raising=False)
        try:
            yield command
        finally:
            run([*prefix, "kill-server"], capture_output=True, check=False)


def test_current_directory_creates_session_and_attaches(
    tmux_server: TmuxCommand, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    attached = []
    monkeypatch.setattr("os.execvp", lambda file, args: attached.append((file, args)))

    assert tmx.main([]) == 0

    result = tmux_server("list-sessions", "-F", "#{session_name}")
    assert result.returncode == 0, result.stderr
    name = "tmx" + str(tmp_path.resolve())
    assert result.stdout.strip() == name
    assert attached == [("tmux", ["tmux", "attach-session", "-t", "=" + name])]
    result = tmux_server("display-message", "-p", "-t", "=" + name + ":", "#{pane_current_path}")
    assert result.stdout.strip() == str(tmp_path.resolve())


@pytest.fixture
def connections(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, list[str]]]:
    calls: list[tuple[str, list[str]]] = []
    monkeypatch.setattr("os.execvp", lambda file, args: calls.append((file, args)))
    return calls


def test_symlink_and_relative_path_reuse_session_without_changing_cwd(
    tmux_server: TmuxCommand,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    connections: list[tuple[str, list[str]]],
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "link").symlink_to(project, target_is_directory=True)
    monkeypatch.chdir(tmp_path)
    assert tmx.main(["project"]) == 0
    before = tmux_server("list-panes", "-a", "-F", "#{session_id}:#{pane_id}:#{pane_pid}").stdout
    assert tmx.main(["link/../link"]) == 0
    after = tmux_server("list-panes", "-a", "-F", "#{session_id}:#{pane_id}:#{pane_pid}").stdout
    assert before == after
    assert connections[0] == connections[1]
    assert connections[0][1][-1] == "=tmx" + str(project.resolve())
    assert Path.cwd() == tmp_path.resolve()


@pytest.mark.parametrize("existing", [False, True])
def test_inside_tmux_switches_to_directory_session(
    tmux_server: TmuxCommand,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    connections: list[tuple[str, list[str]]],
    existing: bool,
) -> None:
    if existing:
        assert tmx.main([str(tmp_path)]) == 0
    monkeypatch.setenv("TMUX", "isolated-test-client")
    assert tmx.main([str(tmp_path)]) == 0
    name = "tmx" + str(tmp_path.resolve())
    assert connections[-1] == ("tmux", ["tmux", "switch-client", "-t", "=" + name])
    result = tmux_server("list-sessions", "-F", "#{session_name}")
    assert result.stdout.strip() == name


def test_directory_names_are_distinct_and_do_not_expand_tmux_formats(
    tmux_server: TmuxCommand, tmp_path: Path, connections: list[tuple[str, list[str]]]
) -> None:
    for dirname, encoded in [
        ("a.b", "a%2Eb"),
        ("a:b", "a%3Ab"),
        ("a_b", "a_b"),
        ("a%2Eb", "a%252Eb"),
        ("space #{pid} café", "space%20%23%7Bpid%7D%20caf%C3%A9"),
    ]:
        directory = tmp_path / dirname
        directory.mkdir()
        assert tmx.main([str(directory)]) == 0
        name = "tmx" + str(tmp_path.resolve()) + "/" + encoded
        assert connections[-1][1][-1] == "=" + name
        target = "=" + name + ":"
        # tmux reads the pane's directory from its process, which may not have started yet.
        deadline = time.monotonic() + 5
        while True:
            result = tmux_server("display-message", "-p", "-t", target, "#{pane_current_path}")
            if result.stdout.strip() == str(directory.resolve()) or time.monotonic() > deadline:
                break
            time.sleep(0.05)
        assert result.returncode == 0, result.stderr
        assert result.stdout.strip() == str(directory.resolve())
    result = tmux_server("list-sessions", "-F", "#{session_name}")
    assert len(result.stdout.splitlines()) == 5


@pytest.mark.parametrize("kind", ["missing", "file"])
def test_invalid_directory_fails_before_invoking_tmux(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    connections: list[tuple[str, list[str]]],
    kind: str,
) -> None:
    path = tmp_path / kind
    if kind == "file":
        path.touch()
    calls = []
    monkeypatch.setattr(subprocess, "run", lambda *args, **_kwargs: calls.append(args))
    with pytest.raises(SystemExit) as error:
        tmx.main([str(path)])
    assert error.value.code == 2
    assert str(path) in capsys.readouterr().err
    assert calls == []
    assert connections == []


def test_missing_tmux_has_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("PATH", str(tmp_path))
    assert tmx.main([str(tmp_path)]) == 127
    assert "tmux" in capsys.readouterr().err


def test_creation_failure_is_reported_without_attaching(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    connections: list[tuple[str, list[str]]],
) -> None:
    def failed_command(args: list[str], **_kwargs: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args, 1, "", "cannot create session\n")

    monkeypatch.setattr(subprocess, "run", failed_command)
    assert tmx.main([str(tmp_path)]) == 1
    assert "cannot create session" in capsys.readouterr().err
    assert connections == []


def test_concurrent_creator_still_attaches(
    tmux_server: TmuxCommand,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    connections: list[tuple[str, list[str]]],
) -> None:
    isolated_run = subprocess.run

    def create_before_request(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        if args[1] == "new-session":
            # A competing caller creates the same session after the existence check.
            created = isolated_run(args, **kwargs)
            assert created.returncode == 0, created.stderr
        return isolated_run(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", create_before_request)
    assert tmx.main([str(tmp_path)]) == 0
    name = "tmx" + str(tmp_path.resolve())
    assert connections == [("tmux", ["tmux", "attach-session", "-t", "=" + name])]
    result = tmux_server("list-sessions", "-F", "#{session_name}")
    assert result.stdout.strip() == name
