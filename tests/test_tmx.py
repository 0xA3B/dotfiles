import json
import shutil
import socket
import subprocess
import tempfile
import time
from collections.abc import Iterator
from itertools import count
from pathlib import Path
from typing import Any, Protocol

import pytest
from support import load_script, skip_unless_ci

tmx = load_script("tmx")


@pytest.fixture(autouse=True)
def _outside_multiplexers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("REX_BLOCK", raising=False)
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("WSL_DISTRO_NAME", raising=False)


class Rex:
    def __init__(self) -> None:
        """Represent an app connected to a shell in the original session."""
        self.sessions: dict[str, tuple[str, Path]] = {}
        self.ids = count(1)
        self.selected = "session:origin"
        self.current = "session:origin"
        self.refuse = False
        self.fail: str | None = None

    def run(
        self, args: list[str], *, check: bool = False, **_kwargs: Any
    ) -> subprocess.CompletedProcess[str]:
        assert args[:2] == ["rex", "--autostart=false"]
        if args[2] == self.fail:
            failed = subprocess.CompletedProcess(args, 7, "", "Rex unavailable")
            if check:
                failed.check_returncode()
            return failed
        reply: dict[str, object] = {}
        match args[2:]:
            case ["whoami", "--json"]:
                reply = {
                    "host_id": "704f7cf5-e1d9-435b-a171-ce0137a08321",
                    "block_id": "block:here",
                    "session_id": self.current,
                }
            case ["client", "inspect", "--json"]:
                reply = {"client": {"client_id": "client:mac"}}
            case ["ls", "--json"]:
                reply = {
                    "sessions": [
                        {"session_id": sid, "label": label}
                        for sid, (label, _) in self.sessions.items()
                    ]
                }
            case ["new", label, "-c", directory, "--json"]:
                sid = f"session:{next(self.ids)}"
                self.sessions[sid] = (label, Path(directory))
                reply = {"session_id": sid}
            case ["-C", "client:mac", "do", "session.select", target]:
                if self.refuse:
                    return subprocess.CompletedProcess(args, 1)
                assert target.startswith("session_id=")
                self.selected = target.removeprefix("session_id=")
            case _:
                pytest.fail(f"Unexpected command: {args}")
        return subprocess.CompletedProcess(args, 0, json.dumps(reply), "")


@pytest.fixture
def rex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Rex:
    server = Rex()
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("REX_BLOCK", "block:here")
    monkeypatch.setattr(subprocess, "run", server.run)
    return server


@pytest.mark.parametrize(
    ("name", "label"),
    [
        ("my project", "my project"),
        ("-x", "./-x"),
        ("/", "root"),
        pytest.param("x" * 130, "x" * 128, id="long-label"),
    ],
)
def test_rex_creates_and_selects_the_directory_session(
    rex: Rex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str, label: str
) -> None:
    monkeypatch.chdir(tmp_path)
    project = tmp_path / name
    if name != "/":
        project.mkdir()
    assert tmx.main(["--", name]) == 0
    assert rex.sessions[rex.selected] == (label, project.resolve())


def test_rex_replaces_a_closed_session(rex: Rex, tmp_path: Path) -> None:
    assert tmx.main([str(tmp_path)]) == 0
    closed = rex.selected
    del rex.sessions[closed]
    assert tmx.main([str(tmp_path)]) == 0
    assert rex.selected != closed
    assert rex.sessions[rex.selected] == (tmp_path.name, tmp_path.resolve())


@pytest.mark.parametrize("failure", ["whoami", "client", "ls", "new"])
def test_rex_propagates_cli_failure_without_switching(
    rex: Rex, tmp_path: Path, failure: str
) -> None:
    rex.fail = failure
    assert tmx.main([str(tmp_path)]) == 7
    assert rex.selected == "session:origin"
    assert not rex.sessions


@pytest.mark.parametrize("state", ["state", ".local/state"])
def test_rex_stores_sessions_in_the_state_directory(
    rex: Rex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, state: str
) -> None:
    if state == ".local/state":
        monkeypatch.delenv("XDG_STATE_HOME")
    assert tmx.main([str(tmp_path)]) == 0
    (index,) = (tmp_path / state / "tmx").glob("*.json")
    assert json.loads(index.read_text())[str(tmp_path.resolve())] == rex.selected


@pytest.mark.parametrize("damaged", [b"[]", b"{", b'{"bad": null}', b"\xff"])
def test_rex_preserves_damaged_index_without_creating_a_session(
    rex: Rex, tmp_path: Path, capsys: pytest.CaptureFixture[str], damaged: bytes
) -> None:
    assert tmx.main([str(tmp_path)]) == 0
    (index,) = (tmp_path / "state/tmx").glob("*.json")
    index.write_bytes(damaged)
    assert tmx.main([str(tmp_path.parent)]) == 1
    assert f"invalid Rex session index: {index}" in capsys.readouterr().err
    assert len(rex.sessions) == 1
    assert index.read_bytes() == damaged


def test_rex_checks_index_writability_before_creating_a_session(rex: Rex, tmp_path: Path) -> None:
    assert tmx.main([str(tmp_path)]) == 0
    (index,) = (tmp_path / "state/tmx").glob("*.json")
    index.with_suffix(".tmp").mkdir()
    assert tmx.main([str(tmp_path.parent)]) == 1
    assert len(rex.sessions) == 1


def test_rex_reports_the_created_session_when_saving_fails(
    rex: Rex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail_replace(_source: Path, _target: Path) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "replace", fail_replace)
    assert tmx.main([str(tmp_path)]) == 1
    (created,) = rex.sessions
    message = capsys.readouterr().err
    assert created in message
    assert "disk full" in message
    assert rex.selected == "session:origin"


def test_rex_reuses_renamed_session_through_symlink(
    rex: Rex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = tmp_path / "project"
    project.mkdir()
    (tmp_path / "link").symlink_to(project)
    monkeypatch.chdir(project)
    assert tmx.main([]) == 0
    original = rex.selected
    rex.sessions[original] = ("renamed", tmp_path)
    rex.selected = "session:origin"
    assert tmx.main(["../link"]) == 0
    assert rex.selected == original
    assert rex.sessions[original] == ("renamed", tmp_path)


def test_rex_distinguishes_same_named_directories(rex: Rex, tmp_path: Path) -> None:
    for parent, label in [("one", "app"), ("two", "app (2)"), ("three", "app (3)"), ("one", "app")]:
        project = tmp_path / parent / "app"
        project.mkdir(parents=True, exist_ok=True)
        assert tmx.main([str(project)]) == 0
        assert rex.sessions[rex.selected] == (label, project.resolve())


def test_rex_retries_selection_without_creating_another_session(rex: Rex, tmp_path: Path) -> None:
    rex.refuse = True
    assert tmx.main([str(tmp_path)]) == 1
    rex.refuse = False
    assert tmx.main([str(tmp_path)]) == 0
    assert len(rex.sessions) == 1
    assert rex.selected in rex.sessions


def test_rex_already_in_session_needs_no_client(rex: Rex, tmp_path: Path) -> None:
    assert tmx.main([str(tmp_path)]) == 0
    rex.current = rex.selected
    rex.fail = "client"
    rex.refuse = True
    assert tmx.main([str(tmp_path)]) == 0


def test_stale_rex_block_does_not_create_a_session(
    rex: Rex, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("REX_BLOCK", "block:stale")
    assert tmx.main([str(tmp_path)]) == 1
    assert not rex.sessions


def test_missing_rex_has_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("REX_BLOCK", "block:here")
    monkeypatch.setenv("PATH", str(tmp_path))
    assert tmx.main([]) == 127
    assert "rex" in capsys.readouterr().err


def require_socket(path: Path) -> None:
    # Some sandboxes deny Unix socket binds. tmux can exit 0 even when the bind fails.
    try:
        with socket.socket(socket.AF_UNIX) as probe:
            probe.bind(str(path))
    except PermissionError as error:
        skip_unless_ci(f"cannot create socket {path}: {error}")
    path.unlink()


def test_rex_recreates_a_closed_session_on_a_private_server(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    binary = shutil.which("rex")
    if binary is None:
        pytest.skip("Rex CLI unavailable")
    run = subprocess.run

    def command(*args: str) -> dict[str, Any]:
        result = run([binary, "--autostart=false", *args], check=True, stdout=subprocess.PIPE)
        return json.loads(result.stdout)

    # Only the desktop app is simulated. Every server command uses a private socket.
    app = Rex()

    def with_app(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
        assert args[:2] == ["rex", "--autostart=false"]
        if args[2] in {"client", "-C"}:
            return app.run(args, **kwargs)
        return run(args, **kwargs)

    with tempfile.TemporaryDirectory(prefix="tmx-") as runtime:
        require_socket(Path(runtime) / "probe")
        for name in (
            "REX_SERVER",
            "REX_HOME",
            "REX_RUNTIME_DIR",
            "REX_CONFIG",
            "REX_CLIENT",
            "REX_SESSION",
        ):
            monkeypatch.delenv(name, raising=False)
        monkeypatch.setenv("HOME", str(tmp_path))
        monkeypatch.setenv("XDG_RUNTIME_DIR", runtime)
        monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
        config = tmp_path / "init.lua"
        config.touch()
        server = subprocess.Popen(  # noqa: S603
            [
                binary,
                "server",
                "run",
                "--restore=false",
                "--config",
                str(config),
                "--state-dir",
                str(tmp_path / "server"),
                "--log-level",
                "error",
            ]
        )
        try:
            deadline = time.monotonic() + 5
            while True:
                assert server.poll() is None
                try:
                    assert command("whoami", "--json")["pid"] == server.pid
                    break
                except subprocess.CalledProcessError:
                    if time.monotonic() >= deadline:
                        raise
                    time.sleep(0.05)
            origin = command("new", "origin", "-c", str(tmp_path), "--json")
            monkeypatch.setenv("REX_BLOCK", origin["initial_windows"][0]["block_ids"][0])
            monkeypatch.setattr(subprocess, "run", with_app)
            project = tmp_path / ("x" * 130)
            project.mkdir()
            assert tmx.main([str(project)]) == 0
            first = app.selected
            session = command("session", "inspect", first, "--json")
            assert session["label"] == "x" * 128
            pane = session["windows"][0]["focused_block_id"]
            deadline = time.monotonic() + 5
            while True:
                process = command("block", "call", "-s", first, "-b", pane, "process")
                cwd = process.get("foreground", {}).get("cwd")
                if cwd == str(project.resolve()) or time.monotonic() >= deadline:
                    break
                time.sleep(0.05)
            assert cwd == str(project.resolve())
            app.selected = origin["session_id"]
            assert tmx.main([str(project)]) == 0
            assert app.selected == first
            assert len(command("ls", "--json")["sessions"]) == 2
            run([binary, "--autostart=false", "kill", first], check=True)
            assert tmx.main([str(project)]) == 0
            assert app.selected != first
            assert command("session", "inspect", app.selected, "--json")["label"] == "x" * 128
        finally:
            server.terminate()
            server.wait(timeout=5)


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
        require_socket(server_socket)
        config = Path(scratch) / "tmux.conf"
        config.write_text("set -g default-shell /bin/sh\nset -g default-command 'sleep 60'\n")
        prefix = [binary, "-S", str(server_socket), "-f", str(config)]

        def command(*args: str) -> subprocess.CompletedProcess[str]:
            return run([*prefix, *args], capture_output=True, text=True, check=False)

        def isolated_run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[Any]:
            assert args[0] == "tmux"
            return run([*prefix, *args[1:]], **kwargs)

        monkeypatch.setattr(subprocess, "run", isolated_run)
        try:
            yield command
        finally:
            run([*prefix, "kill-server"], capture_output=True, check=False)


def assert_pane_directory(tmux: TmuxCommand, session: str, directory: Path) -> None:
    """Wait for tmux to see the new pane's process and report its working directory."""
    expected = str(directory.resolve())
    deadline = time.monotonic() + 5
    while True:
        result = tmux("display-message", "-p", "-t", f"={session}:", "#{pane_current_path}")
        if result.stdout.strip() == expected or time.monotonic() >= deadline:
            break
        time.sleep(0.05)
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == expected


@pytest.mark.parametrize("windows_rex", [False, True], ids=["terminal", "windows-rex"])
def test_current_directory_creates_session_and_attaches(
    tmux_server: TmuxCommand, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, windows_rex: bool
) -> None:
    if windows_rex:
        monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
        monkeypatch.setenv("REX_BLOCK", "block:windows")
        monkeypatch.setattr(shutil, "which", lambda _name: None)
    monkeypatch.chdir(tmp_path)
    attached = []
    monkeypatch.setattr("os.execvp", lambda file, args: attached.append((file, args)))

    assert tmx.main([]) == 0

    result = tmux_server("list-sessions", "-F", "#{session_name}")
    assert result.returncode == 0, result.stderr
    name = "tmx" + str(tmp_path.resolve())
    assert result.stdout.strip() == name
    assert attached == [("tmux", ["tmux", "attach-session", "-t", "=" + name])]
    assert_pane_directory(tmux_server, name, tmp_path)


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
    monkeypatch.setenv("REX_BLOCK", "block:outer")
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
        assert_pane_directory(tmux_server, name, directory)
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
