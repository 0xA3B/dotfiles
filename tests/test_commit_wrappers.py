"""The codex-commit and claude-commit wrappers, run against stand-ins for the agent CLIs.

Each stand-in records its arguments and prints a JSON event stream, so a test checks what the
wrapper passes the agent and what it shows the user, without running an agent.
"""

import json
import os
import selectors
import shlex
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest
from support import BIN_DIR

_CODEX_COMMIT = BIN_DIR / "executable_codex-commit"
_CLAUDE_COMMIT = BIN_DIR / "executable_claude-commit"


def write_fake_agent(fake_bin: Path, command: str, body: str, *, result: str | None = None) -> None:
    """Write a bash stand-in for an agent CLI that records its arguments, then runs `body`.

    With `result`, the stand-in first writes it to the file that --output-last-message names, as
    codex does with its final message.
    """
    lines = [
        "#!/usr/bin/env bash",
        "set -euo pipefail",
        f'printf "%s\\0" "$@" >{shlex.quote(str(fake_bin / f"{command}.args"))}',
    ]
    if result is not None:
        lines += [
            "while (( $# > 0 )); do",
            '  case "$1" in',
            "    -o|--output-last-message) result_file=$2; shift 2 ;;",
            "    *) shift ;;",
            "  esac",
            "done",
            f'printf "%s\\n" {shlex.quote(result)} >"$result_file"',
        ]
    path = fake_bin / command
    path.write_text("\n".join(lines) + "\n" + textwrap.dedent(body))
    path.chmod(0o755)


def agent_args(fake_bin: Path, command: str) -> list[str]:
    """Return the arguments the wrapper passed to the stand-in for `command`."""
    return (fake_bin / f"{command}.args").read_text().split("\0")[:-1]


def emit_json_lines(*events: dict[str, object]) -> str:
    lines = (
        shlex.quote(json.dumps(event, separators=(",", ":"), sort_keys=True)) for event in events
    )
    return "\n".join(f"printf '%s\\n' {line}" for line in lines)


def codex_message(text: str) -> dict[str, object]:
    return {"type": "item.completed", "item": {"id": "1", "type": "agent_message", "text": text}}


def claude_tool_use(name: str, tool_input: dict[str, str]) -> dict[str, object]:
    return {
        "type": "assistant",
        "message": {"content": [{"type": "tool_use", "name": name, "input": tool_input}]},
    }


def claude_brief(message: str) -> dict[str, object]:
    return claude_tool_use("SendUserMessage", {"message": message})


def claude_result(text: str, *, is_error: bool = False) -> dict[str, object]:
    return {
        "type": "result",
        "subtype": "error_during_execution" if is_error else "success",
        "is_error": is_error,
        "result": text,
    }


@pytest.fixture
def fake_bin(tmp_path: Path) -> Path:
    path = tmp_path / "bin"
    path.mkdir()
    return path


def install_wrapper(script: Path, install_dir: Path) -> Path:
    installed_script = install_dir / script.name.removeprefix("executable_")
    shutil.copyfile(script, installed_script)
    installed_script.chmod(0o755)
    return installed_script


def run_wrapper(
    script: Path,
    fake_bin: Path,
    install_dir: Path,
    *,
    standard_input: str | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [str(install_wrapper(script, install_dir))],
        check=False,
        capture_output=True,
        env=os.environ | {"PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}"},
        input=standard_input,
        text=True,
    )


def test_codex_commit_streams_only_progress_and_final_result(
    fake_bin: Path, tmp_path: Path
) -> None:
    stream = emit_json_lines(
        {
            "type": "item.completed",
            "item": {"id": "1", "type": "reasoning", "text": "private detail"},
        },
        codex_message("Progress: planned two commits"),
        {
            "type": "item.completed",
            "item": {
                "id": "3",
                "type": "command_execution",
                "command": "git status",
                "status": "completed",
            },
        },
        codex_message("Progress: created the first commit"),
        codex_message("Created two commits."),
        {"type": "turn.completed", "usage": {}},
    )
    write_fake_agent(
        fake_bin,
        "codex",
        f"""
        {stream}
        printf 'routine codex diagnostic\\n' >&2
        """,
        result="Created two commits.",
    )

    result = run_wrapper(_CODEX_COMMIT, fake_bin, tmp_path)

    assert result.returncode == 0
    assert result.stdout == "Created two commits.\n"
    assert result.stderr == "Progress: planned two commits\nProgress: created the first commit\n"
    # The renderer reads the --json stream and shows only messages that begin with "Progress: ",
    # so the prompt must ask for updates with exactly that prefix.
    args = agent_args(fake_bin, "codex")
    assert "--json" in args
    assert "--ephemeral" not in args
    assert "beginning exactly 'Progress: '" in args[-1]


def test_codex_commit_does_not_forward_standard_input(fake_bin: Path, tmp_path: Path) -> None:
    write_fake_agent(
        fake_bin,
        "codex",
        """
        if IFS= read -r unexpected_input; then
          printf 'unexpected stdin: %s\\n' "$unexpected_input" >&2
          exit 9
        fi
        """,
        result="No changes to commit.",
    )

    result = run_wrapper(
        _CODEX_COMMIT,
        fake_bin,
        tmp_path,
        standard_input="caller input must be ignored\n",
    )

    assert result.returncode == 0
    assert result.stdout == "No changes to commit.\n"
    assert result.stderr == ""


@pytest.mark.parametrize(
    "event",
    [
        {"type": "turn.failed", "error": {"message": "commit hook failed"}},
        {"type": "error", "message": "commit hook failed"},
        {
            "type": "item.completed",
            "item": {"id": "1", "type": "error", "message": "commit hook failed"},
        },
    ],
)
def test_codex_commit_preserves_failure_status_and_diagnostics(
    fake_bin: Path, tmp_path: Path, event: dict[str, object]
) -> None:
    write_fake_agent(
        fake_bin,
        "codex",
        f"""
        {emit_json_lines(event)}
        printf 'codex diagnostic\\n' >&2
        exit 7
        """,
    )

    result = run_wrapper(_CODEX_COMMIT, fake_bin, tmp_path)

    assert result.returncode == 7
    assert result.stdout == ""
    assert "commit hook failed" in result.stderr
    assert "codex diagnostic" in result.stderr


def test_claude_commit_streams_brief_progress_and_final_result(
    fake_bin: Path, tmp_path: Path
) -> None:
    stream = emit_json_lines(
        {
            "type": "assistant",
            "message": {"content": [{"type": "text", "text": "private detail"}]},
        },
        claude_brief("Progress: planned two commits"),
        claude_tool_use("Bash", {"command": "git status"}),
        claude_brief("Progress: created the first commit"),
        claude_brief("Created two commits."),
        claude_result("fallback result"),
    )
    write_fake_agent(
        fake_bin,
        "claude",
        f"""
        {stream}
        printf 'routine claude diagnostic\\n' >&2
        """,
    )

    result = run_wrapper(_CLAUDE_COMMIT, fake_bin, tmp_path)

    assert result.returncode == 0
    assert result.stdout == "Created two commits.\n"
    assert result.stderr == "Progress: planned two commits\nProgress: created the first commit\n"
    # Brief mode sends user-facing messages through SendUserMessage, which the renderer reads from
    # the stream-json output; print mode needs the tool pre-allowed. The renderer shows only
    # messages that begin with "Progress: ", so the prompt must ask for updates with that prefix.
    args = agent_args(fake_bin, "claude")
    assert "--brief" in args
    assert "--verbose" in args
    assert args[args.index("--output-format") + 1] == "stream-json"
    assert "SendUserMessage" in args[args.index("--allowedTools") + 1].split(",")
    assert "beginning exactly 'Progress: '" in args[args.index("-p") + 1]


def test_claude_commit_preserves_failure_status_and_diagnostics(
    fake_bin: Path, tmp_path: Path
) -> None:
    write_fake_agent(
        fake_bin,
        "claude",
        f"""
        {emit_json_lines(claude_result("commit hook failed", is_error=True))}
        printf 'claude diagnostic\\n' >&2
        exit 8
        """,
    )

    result = run_wrapper(_CLAUDE_COMMIT, fake_bin, tmp_path)

    assert result.returncode == 8
    assert result.stdout == ""
    assert "commit hook failed" in result.stderr
    assert "claude diagnostic" in result.stderr


@pytest.mark.parametrize(
    "event",
    [
        {"type": "turn.failed", "error": {"message": "commit hook failed"}},
        {"type": "error", "message": "commit hook failed"},
    ],
)
def test_codex_commit_fails_on_terminal_error_event_when_agent_exits_zero(
    fake_bin: Path, tmp_path: Path, event: dict[str, object]
) -> None:
    write_fake_agent(fake_bin, "codex", emit_json_lines(event), result="Created one commit.")

    result = run_wrapper(_CODEX_COMMIT, fake_bin, tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "commit hook failed" in result.stderr


@pytest.mark.parametrize(
    ("item", "expected_diagnostic"),
    [
        (
            {"id": "1", "type": "error", "message": "unstable feature warning"},
            "codex: unstable feature warning\n",
        ),
        ({"id": "1", "type": "error"}, "codex: Codex warning\n"),
    ],
)
def test_codex_commit_treats_item_error_as_recoverable_when_agent_exits_zero(
    fake_bin: Path,
    tmp_path: Path,
    item: dict[str, object],
    expected_diagnostic: str,
) -> None:
    stream = emit_json_lines(
        {"type": "item.completed", "item": item},
        {"type": "turn.completed", "usage": {}},
    )
    write_fake_agent(fake_bin, "codex", stream, result="Created one commit.")

    result = run_wrapper(_CODEX_COMMIT, fake_bin, tmp_path)

    assert result.returncode == 0
    assert result.stdout == "Created one commit.\n"
    assert result.stderr == expected_diagnostic


def test_claude_commit_fails_on_terminal_error_event_when_agent_exits_zero(
    fake_bin: Path, tmp_path: Path
) -> None:
    write_fake_agent(
        fake_bin, "claude", emit_json_lines(claude_result("commit hook failed", is_error=True))
    )

    result = run_wrapper(_CLAUDE_COMMIT, fake_bin, tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "commit hook failed" in result.stderr


def test_claude_commit_uses_result_when_no_brief_final_message(
    fake_bin: Path, tmp_path: Path
) -> None:
    stream = emit_json_lines(
        claude_brief("Progress: planned one commit"),
        claude_result("Created one commit."),
    )
    write_fake_agent(fake_bin, "claude", stream)

    result = run_wrapper(_CLAUDE_COMMIT, fake_bin, tmp_path)

    assert result.returncode == 0
    assert result.stdout == "Created one commit.\n"
    assert result.stderr == "Progress: planned one commit\n"


@pytest.mark.parametrize(
    ("script", "command", "diagnostic"),
    [
        (_CODEX_COMMIT, "codex", "codex diagnostic"),
        (_CLAUDE_COMMIT, "claude", "claude diagnostic"),
    ],
)
def test_commit_wrapper_reports_renderer_failure_after_successful_agent(
    fake_bin: Path,
    tmp_path: Path,
    script: Path,
    command: str,
    diagnostic: str,
) -> None:
    write_fake_agent(
        fake_bin,
        command,
        f"""
        printf '{{malformed json\\n'
        printf '{diagnostic}\\n' >&2
        """,
    )

    result = run_wrapper(script, fake_bin, tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert diagnostic in result.stderr


@pytest.mark.parametrize(
    ("script", "command"),
    [
        (_CODEX_COMMIT, "codex"),
        (_CLAUDE_COMMIT, "claude"),
    ],
)
def test_commit_wrapper_rejects_non_object_stream_event(
    fake_bin: Path,
    tmp_path: Path,
    script: Path,
    command: str,
) -> None:
    write_fake_agent(
        fake_bin,
        command,
        """
        printf '42\\n'
        printf 'agent diagnostic\\n' >&2
        """,
    )

    result = run_wrapper(script, fake_bin, tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "expected a JSON object stream event" in result.stderr
    assert "agent diagnostic" in result.stderr


@pytest.mark.parametrize(
    ("script", "command", "agent_status"),
    [
        (_CODEX_COMMIT, "codex", 7),
        (_CLAUDE_COMMIT, "claude", 8),
    ],
)
def test_commit_wrapper_prefers_agent_status_when_renderer_also_fails(
    fake_bin: Path,
    tmp_path: Path,
    script: Path,
    command: str,
    agent_status: int,
) -> None:
    write_fake_agent(
        fake_bin,
        command,
        f"""
        printf '{{malformed json\\n'
        printf 'agent diagnostic\\n' >&2
        exit {agent_status}
        """,
    )

    result = run_wrapper(script, fake_bin, tmp_path)

    assert result.returncode == agent_status
    assert result.stdout == ""
    assert "agent diagnostic" in result.stderr


@pytest.mark.parametrize(
    ("script", "command", "agent_status", "invalid_event"),
    [
        (_CODEX_COMMIT, "codex", 7, "{malformed json"),
        (
            _CODEX_COMMIT,
            "codex",
            7,
            '{"type":"item.completed","item":{"type":"agent_message","text":42}}',
        ),
        (_CODEX_COMMIT, "codex", 7, "42"),
        (_CLAUDE_COMMIT, "claude", 8, "{malformed json"),
        (
            _CLAUDE_COMMIT,
            "claude",
            8,
            '{"type":"assistant","message":{"content":[42]}}',
        ),
        (_CLAUDE_COMMIT, "claude", 8, "42"),
    ],
)
def test_commit_wrapper_drains_stream_after_renderer_failure(
    fake_bin: Path,
    tmp_path: Path,
    script: Path,
    command: str,
    agent_status: int,
    invalid_event: str,
) -> None:
    write_fake_agent(
        fake_bin,
        command,
        f"""
        printf '%s\\n' {shlex.quote(invalid_event)}
        for ((index = 0; index < 10000; index++)); do
          printf '{{"type":"ignored","index":%d}}\\n' "$index"
        done
        printf 'agent diagnostic after sustained output\\n' >&2
        exit {agent_status}
        """,
    )

    result = run_wrapper(script, fake_bin, tmp_path)

    assert result.returncode == agent_status
    assert result.stdout == ""
    expected_error = (
        "expected a JSON object stream event"
        if invalid_event == "42"
        else "invalid JSON stream event"
    )
    assert expected_error in result.stderr
    assert "agent diagnostic after sustained output" in result.stderr


@pytest.mark.parametrize(
    "failure", ["exit 7", "printf '{malformed json\\n'"], ids=["agent", "renderer"]
)
def test_codex_commit_suppresses_candidate_result_on_failure(
    fake_bin: Path, tmp_path: Path, failure: str
) -> None:
    write_fake_agent(fake_bin, "codex", failure, result="Created one commit.")

    result = run_wrapper(_CODEX_COMMIT, fake_bin, tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""


def test_claude_commit_suppresses_final_result_when_agent_later_fails(
    fake_bin: Path, tmp_path: Path
) -> None:
    write_fake_agent(
        fake_bin,
        "claude",
        f"""
        {emit_json_lines(claude_result("Created one commit."))}
        printf 'claude diagnostic\\n' >&2
        exit 8
        """,
    )

    result = run_wrapper(_CLAUDE_COMMIT, fake_bin, tmp_path)

    assert result.returncode == 8
    assert result.stdout == ""
    assert "claude diagnostic" in result.stderr


def test_claude_commit_suppresses_final_result_on_trailing_renderer_failure(
    fake_bin: Path, tmp_path: Path
) -> None:
    write_fake_agent(
        fake_bin,
        "claude",
        f"""
        {emit_json_lines(claude_result("Created one commit."))}
        printf '{{malformed json\\n'
        """,
    )

    result = run_wrapper(_CLAUDE_COMMIT, fake_bin, tmp_path)

    assert result.returncode != 0
    assert result.stdout == ""
    assert "invalid JSON stream event" in result.stderr


@pytest.mark.parametrize(
    ("script", "command"),
    [
        (_CODEX_COMMIT, "codex"),
        (_CLAUDE_COMMIT, "claude"),
    ],
)
def test_commit_wrapper_streams_progress_before_agent_exits(
    fake_bin: Path,
    tmp_path: Path,
    script: Path,
    command: str,
) -> None:
    progress = "Progress: planned one commit"
    release_file = tmp_path / "release-agent"
    if command == "codex":
        progress_event = codex_message(progress)
        final_event: dict[str, object] = {"type": "turn.completed", "usage": {}}
        result: str | None = "Created one commit."
    else:
        progress_event = claude_brief(progress)
        final_event = claude_result("Created one commit.")
        result = None
    write_fake_agent(
        fake_bin,
        command,
        f"""
        {emit_json_lines(progress_event)}
        while [[ ! -e "$RELEASE_FILE" ]]; do sleep 0.01; done
        {emit_json_lines(final_event)}
        """,
        result=result,
    )
    environment = os.environ | {
        "PATH": f"{fake_bin}{os.pathsep}{os.environ['PATH']}",
        "RELEASE_FILE": str(release_file),
    }
    process = subprocess.Popen(  # noqa: S603
        [str(install_wrapper(script, tmp_path))],
        env=environment,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    assert process.stderr is not None
    selector = selectors.DefaultSelector()
    selector.register(process.stderr, selectors.EVENT_READ)

    try:
        assert selector.select(timeout=3), "progress was not streamed before the agent exited"
        assert process.stderr.readline() == f"{progress}\n"
        assert process.poll() is None
        release_file.touch()
        stdout, stderr = process.communicate(timeout=5)
    finally:
        release_file.touch(exist_ok=True)
        if process.poll() is None:
            process.kill()
            process.wait(timeout=5)
        selector.close()

    assert process.returncode == 0
    assert stdout == "Created one commit.\n"
    assert stderr == ""
