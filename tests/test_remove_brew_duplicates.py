import shutil
import subprocess
from pathlib import Path

import pytest
from support import BIN_DIR, REPO


@pytest.fixture
def machine(tmp_path: Path) -> Path:
    """Install the Mac command with isolated Homebrew and mise stubs."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    command = bin_dir / "remove-brew-duplicates"
    shutil.copyfile(BIN_DIR / f"executable_{command.name}", command)
    command.chmod(0o755)
    config = tmp_path / ".config/homebrew"
    config.mkdir(parents=True)
    shutil.copy(REPO / "managed/dot_config/homebrew/Brewfile.remove", config)
    (bin_dir / "brew").write_text("""#!/bin/sh
case "$*" in
  "list --formula --full-name") cat "$HOME/installed" ;;
  leaves) cat "$HOME/leaves" ;;
  uninstall*)
    echo "$HOMEBREW_NO_AUTOREMOVE $*" >> "$HOME/removals"
    : > "$HOME/installed"
    ;;
  *) exit 2 ;;
esac
""")
    (bin_dir / "mise").write_text("""#!/bin/sh
[ "$PWD" = "$HOME" ] && [ "$1" = which ] || exit 1
[ "$2" != bat ] || exit 1
echo "$HOME/.local/share/mise/installs/tools/$2"
""")
    for name in ("brew", "mise"):
        (bin_dir / name).chmod(0o755)
    tools = tmp_path / ".local/share/mise/installs/tools"
    tools.mkdir(parents=True)
    for name in ("gh", "nvim", "rg", "git", "jq"):
        (tools / name).touch(mode=0o755)
    (tmp_path / "installed").write_text("gh\nneovim\nripgrep\nbat\njq\ngit\neza\n")
    (tmp_path / "leaves").write_text("gh\nneovim\nripgrep\nbat\ngit\neza\n")
    return tmp_path


def run(machine: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [str(machine / "bin/remove-brew-duplicates"), *args],
        cwd=machine / "bin",
        env={"HOME": str(machine), "PATH": f"{machine}/bin:/usr/bin:/bin"},
        capture_output=True,
        text=True,
        check=False,
    )


def test_preview_keeps_dependencies_and_missing_replacements(machine: Path) -> None:
    result = run(machine)
    assert result.returncode == 0, result.stderr
    assert "Would remove: gh neovim ripgrep" in result.stdout
    assert "Keeping jq" in result.stdout
    assert "Keeping bat" in result.stdout
    assert "Keeping eza" in result.stdout
    assert not (machine / "removals").exists()


def test_apply_removes_only_migrated_leaves_once(machine: Path) -> None:
    for _ in range(2):
        result = run(machine, "--apply")
        assert result.returncode == 0, result.stderr
    assert (machine / "removals").read_text().splitlines() == [
        "1 uninstall --formula gh neovim ripgrep"
    ]


def test_apply_keeps_homebrew_links_but_accepts_internal_mise_links(machine: Path) -> None:
    tools = machine / ".local/share/mise/installs/tools"
    cellar = machine / "Cellar/gh/1.0/bin"
    cellar.mkdir(parents=True)
    (tools / "gh").rename(cellar / "gh")
    (tools / "gh").symlink_to(cellar / "gh")
    (tools / "nvim").rename(tools / "nvim-real")
    (tools / "nvim").symlink_to("nvim-real")

    result = run(machine, "--apply")

    assert result.returncode == 0, result.stderr
    assert "Keeping gh" in result.stdout
    assert (machine / "removals").read_text() == "1 uninstall --formula neovim ripgrep\n"


def test_invalid_arguments_do_not_remove_anything(machine: Path) -> None:
    assert run(machine, "--apply", "git").returncode != 0
    assert not (machine / "removals").exists()


def test_failed_inventory_aborts_before_uninstall(machine: Path) -> None:
    (machine / "leaves").unlink()
    assert run(machine, "--apply").returncode != 0
    assert not (machine / "removals").exists()
