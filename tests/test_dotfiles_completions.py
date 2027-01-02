"""Exercise the installed shell completion entry points with a local registry."""

import os
import shutil
import subprocess
from pathlib import Path

import pytest
from support import REPO, skip_unless_ci


@pytest.mark.parametrize("shell", ["fish", "zsh"])
@pytest.mark.parametrize(
    ("words", "expected", "excluded"),
    [
        ([], "sources", "add"),
        (["--source"], "example", "diff"),
        (["--source", "example"], "add", "sources"),
        (["--source=primary"], "diff", "sources"),
        (["init"], "--apply", "--source"),
    ],
    ids=["aggregate", "names", "scoped", "equals", "bootstrap"],
)
def test_completions(
    tmp_path: Path, shell: str, words: list[str], expected: str, excluded: str
) -> None:
    executable = shutil.which(shell)
    if executable is None:
        skip_unless_ci(f"{shell} is not on PATH")
    stub = tmp_path / "dotfiles"
    stub.write_text('#!/bin/sh\n[ "$*" = sources ] && echo example\n')
    stub.chmod(0o755)
    config = REPO / "managed/dot_config" / shell / "completions"
    if shell == "fish":
        script = 'source "$argv[1]"; complete -C "dotfiles $argv[2]"'
        args = [
            "--no-config",
            "-c",
            script,
            str(config / "dotfiles.fish"),
            " ".join([*words, "--" if expected.startswith("--") else ""]),
        ]
    else:
        # Capture completions at zsh's interactive-only compadd boundary.
        script = """
        compadd() { print -rl -- "$@" }
        _files() { : }
        words=(dotfiles "${@:2}" "")
        CURRENT=${#words}
        source "$1"
        """
        args = ["-f", "-c", script, "zsh", str(config / "_dotfiles"), *words]
    result = subprocess.run(  # noqa: S603
        [executable, *args],
        cwd=tmp_path,
        text=True,
        capture_output=True,
        check=True,
        env={**os.environ, "HOME": str(tmp_path), "PATH": f"{tmp_path}:/usr/bin:/bin"},
    )
    candidates = {line.split("\t")[0] for line in result.stdout.splitlines()}
    assert expected in candidates
    assert excluded not in candidates
