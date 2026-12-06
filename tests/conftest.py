"""Shared pytest fixtures."""

import os
import shutil
import subprocess

import pytest
from support import skip_unless_ci

# The variables that tie a Git command to one repository, such as GIT_DIR and GIT_INDEX_FILE.
# Git sets some of them when it runs a hook, so the pre-push test run inherits them. Without this
# fixture, a test's `git init` in a temporary directory would reinitialize the repository being
# pushed instead.
_REPOSITORY_ENV_VARS = subprocess.run(
    ["git", "rev-parse", "--local-env-vars"],  # noqa: S607
    check=True,
    capture_output=True,
    text=True,
).stdout.split()


@pytest.fixture(autouse=True)
def _isolate_git_from_the_calling_repository(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in _REPOSITORY_ENV_VARS:
        monkeypatch.delenv(name, raising=False)
    for name in list(os.environ):
        if name.startswith(("GIT_CONFIG_KEY_", "GIT_CONFIG_VALUE_")):
            monkeypatch.delenv(name)


@pytest.fixture
def require_chezmoi() -> None:
    """Skip a test that drives a real chezmoi when none is on PATH, except in CI."""
    if shutil.which("chezmoi") is None:
        skip_unless_ci("chezmoi is not on PATH")


@pytest.fixture
def require_nvim() -> None:
    """Skip a test that drives a real Neovim when none with vim.pack is on PATH, except in CI."""
    nvim = shutil.which("nvim")
    if nvim is None:
        skip_unless_ci("nvim is not on PATH")
    has_pack = subprocess.run(  # noqa: S603
        [
            nvim,
            "--clean",
            "--headless",
            "-c",
            "lua if not vim.pack then vim.cmd.cquit() end",
            "-c",
            "qa",
        ],
        check=False,
        capture_output=True,
    )
    if has_pack.returncode != 0:
        skip_unless_ci("nvim is older than 0.12, which added vim.pack")
