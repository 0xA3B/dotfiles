import os
import shutil
import subprocess
import textwrap
from pathlib import Path

import pytest

_SHIM = (
    Path(__file__).resolve().parent.parent
    / "managed"
    / "dot_local"
    / "bin"
    / "executable_update-all-unattended"
)


@pytest.fixture
def home(tmp_path: Path) -> Path:
    """A home directory whose ~/.local/bin holds the shim and stubs for the commands it runs.

    The tests limit PATH to the system directories, so the shim finds these stubs only through the
    PATH it builds itself, and a missing stub cannot fall through to a real update-all.
    """
    path = tmp_path / "home"
    bin_dir = path / ".local" / "bin"
    bin_dir.mkdir(parents=True)
    installed = bin_dir / "update-all-unattended"
    shutil.copyfile(_SHIM, installed)
    installed.chmod(0o755)
    write_date_stub(bin_dir, "2026-12-01", "12")
    write_ioreg_stub(bin_dir, capabilities=15)
    write_stub(bin_dir, "curl", "exit 0\n")
    write_stub(
        bin_dir,
        "caffeinate",
        textwrap.dedent("""\
            printf '%s\\n' "$*" >>"$HOME/caffeinate.log"
            shift
            exec "$@"
            """),
    )
    write_stub(bin_dir, "osascript", 'printf \'%s\\n\' "$@" >>"$HOME/osascript.log"\n')
    write_stub(bin_dir, "update-all", 'printf "PATH=%s\\n" "$PATH"\necho updated\n')
    return path


def write_stub(bin_dir: Path, name: str, body: str) -> None:
    script = bin_dir / name
    script.write_text("#!/bin/sh\n" + body)
    script.chmod(0o755)


def write_date_stub(bin_dir: Path, day: str, hour: str) -> None:
    write_stub(
        bin_dir,
        "date",
        textwrap.dedent(f"""\
            case "${{1:-}}" in
              +*) printf '{day} {hour}\\n' ;;
              *) printf 'Tue Dec  1 {hour}:00:00 EST 2026\\n' ;;
            esac
            """),
    )


def write_ioreg_stub(bin_dir: Path, *, capabilities: int | None) -> None:
    if capabilities is None:
        write_stub(bin_dir, "ioreg", "exit 1\n")
        return
    write_stub(
        bin_dir,
        "ioreg",
        textwrap.dedent(f"""\
            cat <<'EOF'
            +-o IOPMrootDomain  <class IOPMrootDomain, id 0x1000002c7>
                {{
                  "System Capabilities" = {capabilities}
                }}
            EOF
            """),
    )


def run_shim(home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    environment = {
        key: value
        for key, value in os.environ.items()
        if key not in {"XDG_CACHE_HOME", "XDG_STATE_HOME"}
    } | {"HOME": str(home), "PATH": "/usr/bin:/bin"}
    return subprocess.run(  # noqa: S603
        [str(home / ".local" / "bin" / "update-all-unattended"), *args],
        check=False,
        capture_output=True,
        env=environment,
        text=True,
    )


def log_path(home: Path) -> Path:
    return home / "Library" / "Logs" / "update-all.log"


def read_log(home: Path) -> str:
    return log_path(home).read_text()


def stamp_path(home: Path) -> Path:
    return home / ".local" / "state" / "update-all" / "last-run"


def notifications(home: Path) -> list[str]:
    log = home / "osascript.log"
    return log.read_text().splitlines() if log.exists() else []


def caffeinate_calls(home: Path) -> list[str]:
    log = home / "caffeinate.log"
    return log.read_text().splitlines() if log.exists() else []


def test_a_clean_run_logs_the_output_stamps_today_and_uses_caffeinate(home: Path) -> None:
    result = run_shim(home)

    assert result.returncode == 0, result.stderr
    assert "updated\n" in read_log(home)
    assert stamp_path(home).read_text().strip() == "2026-12-01"
    assert caffeinate_calls(home) == ["-i update-all"]
    assert notifications(home) == []


def test_update_all_runs_with_the_user_tools_on_path(home: Path) -> None:
    run_shim(home)

    path_line = next(line for line in read_log(home).splitlines() if line.startswith("PATH="))
    entries = path_line.removeprefix("PATH=").split(":")
    assert entries[:5] == [
        f"{home}/.local/bin",
        f"{home}/.local/share/mise/shims",
        "/opt/homebrew/bin",
        "/opt/homebrew/sbin",
        "/usr/local/bin",
    ]


def test_a_failed_run_notifies_stamps_today_and_keeps_the_status(home: Path) -> None:
    write_stub(
        home / ".local" / "bin",
        "update-all",
        textwrap.dedent("""\
            printf 'Failed steps:\\n  Homebrew\\n  uv tools\\n' >&2
            exit 1
            """),
    )

    result = run_shim(home)

    assert result.returncode == 1
    assert stamp_path(home).read_text().strip() == "2026-12-01"
    assert notifications(home)[-2:] == [
        "Failed: Homebrew, uv tools",
        "See ~/Library/Logs/update-all.log",
    ]


def test_a_failure_without_a_step_list_notifies_with_the_exit_status(home: Path) -> None:
    write_stub(home / ".local" / "bin", "update-all", "exit 3\n")

    result = run_shim(home)

    assert result.returncode == 3
    assert notifications(home)[-2:] == [
        "update-all exited with status 3",
        "See ~/Library/Logs/update-all.log",
    ]


def test_each_run_replaces_the_previous_log(home: Path) -> None:
    run_shim(home)
    write_date_stub(home / ".local" / "bin", "2026-12-02", "12")
    run_shim(home)

    assert read_log(home).count("update-all-unattended started") == 1
    assert stamp_path(home).read_text().strip() == "2026-12-02"


def test_skips_before_noon_without_stamping_or_creating_a_log(home: Path) -> None:
    write_date_stub(home / ".local" / "bin", "2026-12-01", "08")

    result = run_shim(home)

    assert result.returncode == 0
    assert not log_path(home).exists()
    assert not stamp_path(home).exists()
    assert caffeinate_calls(home) == []


def test_skips_when_already_stamped_today_without_clobbering_the_log(home: Path) -> None:
    run_shim(home)
    log_path(home).write_text("previous log\n")

    result = run_shim(home)

    assert result.returncode == 0
    assert read_log(home) == "previous log\n"
    assert len(caffeinate_calls(home)) == 1


def test_skips_during_darkwake_without_stamping_or_clobbering_the_log(home: Path) -> None:
    # 9 = 0x1 (CPU) | 0x8 (Network), without 0x2 (Graphics)
    write_ioreg_stub(home / ".local" / "bin", capabilities=9)

    result = run_shim(home)

    assert result.returncode == 0
    assert not log_path(home).exists()
    assert not stamp_path(home).exists()
    assert caffeinate_calls(home) == []


def test_skips_when_system_capabilities_cannot_be_read(home: Path) -> None:
    write_ioreg_stub(home / ".local" / "bin", capabilities=None)

    result = run_shim(home)

    assert result.returncode == 0
    assert not log_path(home).exists()
    assert not stamp_path(home).exists()
    assert caffeinate_calls(home) == []


def test_skips_when_network_is_unreachable_without_stamping(home: Path) -> None:
    write_stub(home / ".local" / "bin", "curl", "exit 6\n")

    result = run_shim(home)

    assert result.returncode == 0
    assert not log_path(home).exists()
    assert not stamp_path(home).exists()
    assert caffeinate_calls(home) == []


def test_force_bypasses_schedule_stamp_wake_and_network_gates(home: Path) -> None:
    write_date_stub(home / ".local" / "bin", "2026-12-01", "08")
    write_ioreg_stub(home / ".local" / "bin", capabilities=9)
    write_stub(home / ".local" / "bin", "curl", "exit 6\n")
    stamp_path(home).parent.mkdir(parents=True, exist_ok=True)
    stamp_path(home).write_text("2026-12-01\n")

    result = run_shim(home, "--force")

    assert result.returncode == 0
    assert "updated\n" in read_log(home)
    assert caffeinate_calls(home) == ["-i update-all"]


def test_rejects_unknown_arguments(home: Path) -> None:
    result = run_shim(home, "--bogus")

    assert result.returncode == 2
    assert "usage: update-all-unattended [--force]" in result.stderr
    assert not log_path(home).exists()
