import shutil
import subprocess
import textwrap
from pathlib import Path

_SCRIPT = (
    Path(__file__).resolve().parent.parent / "managed" / "dot_local" / "bin" / "executable_opsvc"
)


def _write_executable(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(textwrap.dedent(content), encoding="utf-8")
    path.chmod(0o755)


def _install_opsvc(tmp_path: Path) -> tuple[Path, Path, Path]:
    local_bin = tmp_path / "local-bin"
    local_bin.mkdir()
    opsvc = local_bin / "opsvc"
    shutil.copyfile(_SCRIPT, opsvc)
    opsvc.chmod(0o755)

    homebrew_prefix = tmp_path / "homebrew"
    op_log = tmp_path / "op.log"
    _write_executable(
        homebrew_prefix / "bin" / "op",
        """\
        #!/bin/sh
        printf 'TOKEN=%s\\nARGS=%s\\n' "${OP_SERVICE_ACCOUNT_TOKEN:-}" "$*" >"$OP_LOG"
        """,
    )
    return opsvc, homebrew_prefix, op_log


def _run_opsvc(
    opsvc: Path,
    *,
    homebrew_prefix: Path,
    op_log: Path,
    path_dir: Path,
    args: tuple[str, ...] = ("whoami",),
    extra_env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    env = {
        "PATH": str(path_dir),
        "HOMEBREW_PREFIX": str(homebrew_prefix),
        "OP_LOG": str(op_log),
    }
    if extra_env is not None:
        env.update(extra_env)
    return subprocess.run(  # noqa: S603
        [str(opsvc), *args],
        check=False,
        capture_output=True,
        env=env,
        text=True,
    )


def test_opsvc_loads_token_from_keychain_and_forwards_args(tmp_path: Path) -> None:
    opsvc, homebrew_prefix, op_log = _install_opsvc(tmp_path)
    tools_bin = tmp_path / "tools-bin"
    security_log = tmp_path / "security.log"
    _write_executable(
        tools_bin / "security",
        """\
        #!/bin/sh
        printf '%s\\n' "$*" >"$SECURITY_LOG"
        printf '%s\\n' "keychain-token-123"
        """,
    )

    result = _run_opsvc(
        opsvc,
        homebrew_prefix=homebrew_prefix,
        op_log=op_log,
        path_dir=tools_bin,
        args=("run", "--", "env"),
        extra_env={"SECURITY_LOG": str(security_log)},
    )

    assert result.returncode == 0, result.stderr
    assert security_log.read_text(encoding="utf-8").strip() == (
        "find-generic-password -s op-automation-token -w"
    )
    assert op_log.read_text(encoding="utf-8") == "TOKEN=keychain-token-123\nARGS=run -- env\n"


def test_opsvc_preserves_existing_service_account_token(tmp_path: Path) -> None:
    opsvc, homebrew_prefix, op_log = _install_opsvc(tmp_path)
    tools_bin = tmp_path / "tools-bin"
    _write_executable(
        tools_bin / "security",
        """\
        #!/bin/sh
        echo "security should not be called" >&2
        exit 99
        """,
    )

    result = _run_opsvc(
        opsvc,
        homebrew_prefix=homebrew_prefix,
        op_log=op_log,
        path_dir=tools_bin,
        args=("whoami",),
        extra_env={"OP_SERVICE_ACCOUNT_TOKEN": "preset-token"},
    )

    assert result.returncode == 0, result.stderr
    assert op_log.read_text(encoding="utf-8") == "TOKEN=preset-token\nARGS=whoami\n"


def test_opsvc_fails_closed_when_keychain_token_is_missing(tmp_path: Path) -> None:
    opsvc, homebrew_prefix, op_log = _install_opsvc(tmp_path)
    tools_bin = tmp_path / "tools-bin"
    _write_executable(
        tools_bin / "security",
        """\
        #!/bin/sh
        exit 44
        """,
    )

    result = _run_opsvc(
        opsvc,
        homebrew_prefix=homebrew_prefix,
        op_log=op_log,
        path_dir=tools_bin,
    )

    assert result.returncode == 1
    assert "op-automation-token not found in keychain" in result.stderr
    assert not op_log.exists()


def test_opsvc_linux_uses_only_automation_entry(tmp_path: Path) -> None:
    opsvc, prefix, log = _install_opsvc(tmp_path)
    tools = tmp_path / "tools"
    _write_executable(
        tools / "secret-tool",
        """\
        #!/bin/sh
        [ "$*" = "lookup service op-automation-token" ] || exit 1
        echo fixture
        """,
    )
    _write_executable(tools / "op", "#!/bin/sh\nexit 16\n")
    managed = tmp_path / ".local/share/mise/installs/1password-cli/latest/op"
    managed.parent.mkdir(parents=True)
    shutil.move(prefix / "bin/op", managed)
    result = _run_opsvc(
        opsvc, homebrew_prefix=prefix, op_log=log, path_dir=tools, extra_env={"HOME": str(tmp_path)}
    )
    assert result.returncode == 0, result.stderr
    assert log.read_text() == "TOKEN=fixture\nARGS=whoami\n"
    assert "fixture" not in result.stdout + result.stderr


def test_opsvc_linux_fails_closed_on_empty_entry(tmp_path: Path) -> None:
    opsvc, prefix, log = _install_opsvc(tmp_path)
    tools = tmp_path / "tools"
    _write_executable(tools / "secret-tool", "#!/bin/sh\nexit 0\n")
    result = _run_opsvc(opsvc, homebrew_prefix=prefix, op_log=log, path_dir=tools)
    assert result.returncode == 1
    assert not log.exists()
