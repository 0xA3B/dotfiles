import os
import subprocess
import sys
from pathlib import Path

import pytest
from support import REPO

pytestmark = pytest.mark.usefixtures("require_chezmoi")


def git(repo: Path, *args: str) -> str:
    return subprocess.run(  # noqa: S603
        ["git", "-C", str(repo), *args],  # noqa: S607
        check=True,
        text=True,
        capture_output=True,
    ).stdout.strip()


def init(repo: Path) -> None:
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    (repo / ".gitignore").write_text("/managed-*/\n")
    git(repo, "add", ".gitignore")
    git(repo, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", "init")


@pytest.fixture
def thread(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    home = tmp_path / "home"
    config = home / ".config"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setenv("GIT_ALLOW_PROTOCOL", "file")
    monkeypatch.delenv("DOTFILES_WORKTREE_SOURCES", raising=False)
    live = tmp_path / "live"
    init(live)
    (live / "managed").mkdir()
    init(live / "managed-private")
    init(live / "managed-work")
    (config / "chezmoi").mkdir(parents=True)
    (config / "chezmoi/chezmoi.toml").write_text(
        f'sourceDir = "{live / "managed"}"\n[data]\nwork_machine = false\n'
        '[data.dotfiles_sources]\nprivate="git@example.invalid:private"\nwork="git@example.invalid:work"\n'
    )
    path = tmp_path / "thread"
    git(live, "worktree", "add", "-b", "feat/example", str(path))
    return path


def worktrees(thread: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(REPO / "scripts/secondary_worktrees.py"), *args],
        cwd=thread,
        check=check,
        capture_output=True,
        text=True,
    )


def test_worktree_help_describes_both_actions(tmp_path: Path) -> None:
    result = worktrees(tmp_path, "--help")
    assert "setup" in result.stdout
    assert "cleanup" in result.stdout


@pytest.mark.parametrize(
    "args", [[], ["unknown"], ["setup", "extra"]], ids=["missing", "invalid", "extra"]
)
def test_invalid_worktree_arguments_do_not_touch_checkout(thread: Path, args: list[str]) -> None:
    result = worktrees(thread, *args, check=False)
    assert result.returncode == 2
    assert "usage:" in result.stderr
    assert not (thread / "managed-private").exists()


def test_setup_links_only_private_on_a_personal_machine(thread: Path) -> None:
    live = thread.parent / "live/managed-private"
    (live / "unsaved").touch()
    worktrees(thread, "setup")
    child = thread / "managed-private"
    assert (child / ".git").is_file()
    assert git(child, "branch", "--show-current") == "feat/example"
    assert (
        Path(git(child, "rev-parse", "--path-format=absolute", "--git-common-dir")) == live / ".git"
    )
    assert not (child / "unsaved").exists()
    assert git(live, "branch", "--show-current") == "main"
    assert not (thread / "managed-work").exists()
    worktrees(thread, "setup")
    worktrees(thread, "cleanup")
    assert not child.exists()
    assert git(live, "branch", "--list", "feat/example") == "feat/example"
    worktrees(thread, "cleanup")
    worktrees(thread, "setup")
    assert git(child, "branch", "--show-current") == "feat/example"


def test_cleanup_leaves_private_edits_and_unowned_checkouts(thread: Path) -> None:
    other = thread / "managed-work"
    init(other)
    worktrees(thread, "setup")
    note = thread / "managed-private/note"
    note.write_text("unsaved")
    worktrees(thread, "cleanup", check=False)
    assert note.read_text() == "unsaved"
    assert (other / ".git").is_dir()


def test_existing_private_checkout_is_untouched(thread: Path) -> None:
    child = thread / "managed-private"
    init(child)
    worktrees(thread, "setup")
    worktrees(thread, "cleanup")
    assert git(child, "branch", "--show-current") == "main"


def test_work_requires_opt_in(thread: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    config = Path.home() / ".config/chezmoi/chezmoi.toml"
    config.write_text(config.read_text().replace("work_machine = false", "work_machine = true"))
    worktrees(thread, "setup")
    assert not (thread / "managed-private").exists()
    assert not (thread / "managed-work").exists()
    monkeypatch.setenv("DOTFILES_WORKTREE_SOURCES", "work")
    worktrees(thread, "setup")
    assert (thread / "managed-work/.git").is_file()
    monkeypatch.delenv("DOTFILES_WORKTREE_SOURCES")
    worktrees(thread, "cleanup")
    assert not (thread / "managed-work").exists()


def test_cleanup_keeps_a_replacement_linked_worktree(thread: Path) -> None:
    live = thread.parent / "live/managed-private"
    child = thread / "managed-private"
    worktrees(thread, "setup")
    git(live, "worktree", "remove", str(child))
    git(live, "worktree", "add", str(child), "feat/example")
    worktrees(thread, "cleanup")
    assert (child / ".git").is_file()


def test_cleanup_keeps_ignored_files(thread: Path) -> None:
    worktrees(thread, "setup")
    ignored = thread / "managed-private/managed-local/note"
    ignored.parent.mkdir()
    ignored.touch()
    worktrees(thread, "cleanup")
    assert ignored.exists()


def test_cleanup_keeps_a_detached_private_checkout(thread: Path) -> None:
    worktrees(thread, "setup")
    child = thread / "managed-private"
    git(child, "switch", "--detach")
    worktrees(thread, "cleanup")
    assert (child / ".git").is_file()
