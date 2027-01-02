"""Test one-off upgrades without changing the user's global tools."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from support import BIN_DIR, skip_unless_ci


@pytest.fixture
def command(tmp_path: Path) -> Path:
    target = tmp_path / "mise-upgrade-now"
    shutil.copyfile(BIN_DIR / "executable_mise-upgrade-now", target)
    target.chmod(0o755)
    return target


def run(command: Path, *args: str) -> subprocess.CompletedProcess[str]:
    home = command.parent
    return subprocess.run(  # noqa: S603
        [str(command), *args],
        env={
            "HOME": str(home),
            "PATH": f"{home}:/usr/bin:/bin",
            "MISE_OFFLINE": "1",
            "MISE_AUTO_INSTALL": "false",
        },
        cwd=home,
        text=True,
        capture_output=True,
        check=False,
    )


@pytest.fixture
def stub(command: Path) -> Path:
    mise = command.with_name("mise")
    mise.write_text("""#!/bin/sh
if [ "$*" = "ls --global --json" ]; then
  echo '{"bat":[],"codex":[],"claude-code":[],"npm:ntn":[],"node":[]}'
  exit 0
fi
echo "$*" > "$HOME/call"
[ ! -f "$HOME/succeed" ] || exit 0
exit 17
""")
    mise.chmod(0o755)
    return command


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["codex"], "codex"),
        (["claude"], "claude-code"),
        (["node"], "node"),
        (["--dry-run", "npm:ntn"], "--dry-run npm:ntn"),
    ],
)
def test_one_global_upgrade_preserves_status(stub: Path, args: list[str], expected: str) -> None:
    result = run(stub, *args)
    assert result.returncode == 17, result.stderr
    assert stub.with_name("call").read_text().strip() == (
        f"upgrade --global --minimum-release-age 0s {expected}"
    )


@pytest.mark.parametrize(
    "args",
    [[], [""], ["--dry-run"], ["--bump"], ["node", "codex"], ["node@latest"], ["unknown"]],
)
def test_rejects_unscoped_or_unknown_upgrades(stub: Path, args: list[str]) -> None:
    assert run(stub, *args).returncode != 0
    assert not stub.with_name("call").exists()


@pytest.mark.parametrize(
    ("args", "status", "cleared"),
    [
        pytest.param(["bat"], 0, True, id="upgrade"),
        pytest.param(["--dry-run", "bat"], 0, False, id="preview"),
        pytest.param(["bat"], 17, False, id="failure"),
        pytest.param(["node"], 0, False, id="other-tool"),
    ],
)
def test_bat_cache_after_upgrade(
    stub: Path, args: list[str], status: int, *, cleared: bool
) -> None:
    if status == 0:
        stub.with_name("succeed").touch()
    bat = stub.with_name("bat")
    bat.write_text('#!/bin/sh\necho "$*" > "$HOME/bat-call"\n')
    bat.chmod(0o755)
    result = run(stub, *args)
    assert result.returncode == status, result.stderr
    call = stub.with_name("bat-call")
    if cleared:
        assert call.read_text().strip() == "cache --clear"
    else:
        assert not call.exists()


def test_real_bat_cache_clear(tmp_path: Path) -> None:
    bat = shutil.which("bat")
    if bat is None:
        pytest.skip("bat is not installed")
    cache = tmp_path / "cache"
    env = {**os.environ, "BAT_CACHE_PATH": str(cache), "BAT_CONFIG_DIR": str(tmp_path)}
    actual = subprocess.check_output([bat, "--cache-dir"], env=env, text=True)  # noqa: S603
    assert Path(actual.strip()).resolve() == cache.resolve()
    subprocess.run([bat, "cache", "--build"], env=env, check=True)  # noqa: S603
    assert list(cache.glob("*.bin"))
    subprocess.run([bat, "cache", "--clear"], env=env, check=True)  # noqa: S603
    assert not list(cache.glob("*.bin"))


def test_real_mise_preview_keeps_global_config(command: Path) -> None:
    mise = shutil.which("mise")
    if mise is None:
        skip_unless_ci("mise is not on PATH")
    command.with_name("mise").symlink_to(mise)
    config = command.parent / ".config/mise/config.toml"
    config.parent.mkdir(parents=True)
    original = '[settings]\nminimum_release_age = "3d"\n[tools]\nnode = "lts"\n'
    config.write_text(original)
    result = run(command, "--dry-run", "node")
    assert result.returncode == 0, result.stderr
    assert config.read_text() == original
