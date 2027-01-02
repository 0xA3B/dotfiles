import json
import shutil
import subprocess
from pathlib import Path

import pytest
from support import BIN_DIR, REPO, skip_unless_ci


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


def run(machine: Path, *args: str, **env: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [str(machine / "bin/remove-brew-duplicates"), *args],
        cwd=machine / "bin",
        env={"HOME": str(machine), "PATH": f"{machine}/bin:/usr/bin:/bin", **env},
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


def test_preview_with_real_mise(machine: Path) -> None:
    mise = shutil.which("mise")
    if mise is None:
        skip_unless_ci("mise is not on PATH")
    (machine / "bin/mise").unlink()
    (machine / "bin/mise").symlink_to(mise)
    config = machine / ".config/mise/config.toml"
    config.parent.mkdir()
    config.write_text('[tools]\nripgrep = "14.1.1"\n')
    rg = machine / ".local/share/mise/installs/ripgrep/14.1.1/.mise-bins/rg"
    rg.parent.mkdir(parents=True)
    rg.touch(mode=0o755)

    result = run(machine, MISE_OFFLINE="1", MISE_AUTO_INSTALL="false")

    assert result.returncode == 0, result.stderr
    assert "Would remove: ripgrep" in result.stdout.splitlines()
    assert "Keeping gh" in result.stdout


def test_apply_with_real_homebrew(machine: Path) -> None:
    # GitHub's Ubuntu runner installs Homebrew outside PATH.
    brew = shutil.which("brew") or shutil.which("brew", path="/home/linuxbrew/.linuxbrew/bin")
    if brew is None:
        skip_unless_ci("Homebrew is unavailable")
    # Homebrew derives its prefix from the launcher and can use the repository's own Cellar
    # when the launcher is a symlink. Copy both parts into an isolated prefix.
    launcher = machine / "bin/brew"
    source = Path(brew).resolve()
    shutil.copy2(source, launcher)
    shutil.copytree(
        source.parents[1] / "Library/Homebrew", machine / "Library/Homebrew", symlinks=True
    )
    # A local core tap prevents Homebrew from fetching formula definitions.
    tap = machine / "Library/Taps/homebrew/homebrew-core/Formula"
    tap.mkdir(parents=True)
    cellar = machine / "Cellar"
    for name, deps in (("gh", ["jq"]), ("jq", [])):
        keg = cellar / name / "1.0"
        keg.mkdir(parents=True)
        (tap / f"{name}.rb").write_text(
            f"class {name.capitalize()} < Formula\n"
            f'  url "https://example.invalid/{name}-1.0.tar.gz"\nend\n'
        )
        receipt = {
            "homebrew_version": "7.0.0",
            "runtime_dependencies": [{"full_name": dep, "version": "1.0"} for dep in deps],
        }
        (keg / "INSTALL_RECEIPT.json").write_text(json.dumps(receipt))
    env = {
        "HOMEBREW_NO_AUTO_UPDATE": "1",
        "HOMEBREW_NO_ANALYTICS": "1",
        "HOMEBREW_NO_INSTALL_FROM_API": "1",
        "HOMEBREW_TEMP": str(machine / "tmp"),
    }
    (machine / "tmp").mkdir()
    probe = subprocess.run(  # noqa: S603
        [str(launcher), "--cellar"],
        env={"HOME": str(machine), "PATH": "/usr/bin:/bin", **env},
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(probe.stdout.strip()).resolve() == cellar.resolve()

    result = run(machine, "--apply", **env)

    assert result.returncode == 0, result.stderr
    assert "Keeping jq" in result.stdout
    assert not (cellar / "gh/1.0").exists()
    assert (cellar / "jq/1.0").is_dir()
