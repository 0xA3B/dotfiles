"""Pair a linked T3 worktree with local Git worktrees of its active Secondary sources."""

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def output(*args: str) -> str:
    """Read one command result without inheriting its stdout in the T3 terminal."""
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()  # noqa: S603


def git(repo: Path, *args: str) -> str:
    """Run Git in the specified checkout, never the caller's current repository."""
    return output("git", "-C", str(repo), *args)


def setup(root: Path, live: Path, records: Path) -> None:
    """Create only explicitly enabled local worktrees. Existing paths belong to their owner."""
    data = json.loads(output("chezmoi", "data", "--format", "json"))
    default = "private" if data.get("work_machine") is False else ""
    enabled = os.environ.get("DOTFILES_WORKTREE_SOURCES", default).split()
    branch = git(root, "branch", "--show-current") or f"t3/{root.name}"
    for name, url in data.get("dotfiles_sources", {}).items():
        if name not in enabled or not url:
            continue
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name) or name == "primary":
            raise ValueError(f"invalid secondary source name: {name}")
        source = live / f"managed-{name}"
        target = root / source.name
        if target.exists(follow_symlinks=False):
            continue
        if source.is_symlink() or not (source / ".git").is_dir():
            print(f"Skipping {source.name}: no local checkout. Run dotfiles --source {name} init.")
            continue
        git(root, "check-ignore", "-q", "--", f"{source.name}/")
        git(source, "check-ref-format", "--branch", branch)
        if git(source, "branch", "--list", branch):
            git(source, "worktree", "add", str(target), branch)
        else:
            git(source, "worktree", "add", "--no-track", "-b", branch, str(target), "HEAD")
        # Keep ownership outside the checkout so a branch cannot opt itself into deletion.
        records.mkdir(exist_ok=True)
        record = records / source.name
        git_dir = Path(git(target, "rev-parse", "--absolute-git-dir"))
        # Git can reuse this directory name after a manual removal and re-add.
        (git_dir / "dotfiles-owner").write_text(str(record))
        record.write_text(str(git_dir))
        print(f"Created {source.name} on {branch}")


def cleanup(root: Path, live: Path, records: Path) -> None:
    """Remove clean worktrees we created, even if their source was later disabled."""
    for record in records.glob("managed-*"):
        target = root / record.name
        source = live / record.name
        if not target.exists(follow_symlinks=False):
            continue
        if target.is_symlink() or source.is_symlink() or not (target / ".git").is_file():
            continue
        git_dir = Path(record.read_text())
        owner = git_dir / "dotfiles-owner"
        if not owner.is_file() or owner.read_text() != str(record):
            continue
        if git(target, "rev-parse", "--absolute-git-dir") != str(git_dir):
            continue
        if not git(target, "branch", "--show-current"):
            print(f"Keeping {target}: detached HEAD", file=sys.stderr)
            continue
        if git(target, "status", "--porcelain", "--ignored", "--untracked-files=all"):
            print(f"Keeping {target}: local changes or ignored files", file=sys.stderr)
            continue
        git(source, "worktree", "remove", str(target))
        record.unlink()
        print(f"Removed {target.name}, kept its branch")


def main(argv: list[str] | None = None) -> None:
    """Operate only inside a linked worktree of the live dotfiles repository."""
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "action",
        choices=("setup", "cleanup"),
        help="link enabled sources or remove clean worktrees created by setup",
    )
    args = parser.parse_args(argv)

    root = Path.cwd()
    if not (root / ".git").is_file():
        return
    live = Path(output("chezmoi", "source-path")).resolve().parent
    if (
        root == live
        or Path(git(root, "rev-parse", "--path-format=absolute", "--git-common-dir"))
        != live / ".git"
    ):
        return
    records = Path(git(root, "rev-parse", "--absolute-git-dir")) / "dotfiles-worktrees"
    if args.action == "setup":
        setup(root, live, records)
    else:
        cleanup(root, live, records)


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError as exc:
        sys.exit(exc.stderr.strip() or f"{exc.cmd[0]} exited {exc.returncode}")
    except (ValueError, OSError) as exc:
        sys.exit(str(exc))
