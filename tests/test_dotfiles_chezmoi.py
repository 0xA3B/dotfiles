"""Smoke test of the dotfiles wrapper against a real chezmoi binary.

test_dotfiles.py fakes chezmoi; this test checks the parts the fake assumes, such as the
output of chezmoi source-path and chezmoi data.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parent.parent / "managed/dot_local/bin/executable_dotfiles"

pytestmark = pytest.mark.usefixtures("require_chezmoi")


def git(cwd: Path, *args: str) -> None:
    subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)  # noqa: S603, S607


def commit(cwd: Path, message: str) -> None:
    git(cwd, "add", ".")
    git(cwd, "-c", "user.name=T", "-c", "user.email=t@example.invalid", "commit", "-qm", message)


@pytest.fixture
def machine(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A home directory whose chezmoi config names a primary source and one secondary."""
    home = tmp_path / "home"
    config = home / ".config"
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")

    primary = tmp_path / "repo" / "managed"
    primary.mkdir(parents=True)
    (primary / "dot_primary").write_text("primary\n")

    origin = tmp_path / "work-origin"
    origin.mkdir()
    (origin / "dot_work").write_text("work\n")
    git(origin, "init", "--quiet")
    commit(origin, "init")

    (config / "chezmoi").mkdir(parents=True)
    (config / "chezmoi" / "chezmoi.toml").write_text(
        f'sourceDir = "{primary}"\n\n[data.dotfiles_sources]\nwork = "{origin}"\n'
    )
    return home


def dotfiles(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(_SCRIPT), *args], capture_output=True, text=True, check=False
    )


def test_init_clones_and_applies_the_secondary_with_its_own_state(machine: Path) -> None:
    result = dotfiles("init")

    assert result.returncode == 0, result.stderr
    assert (machine / ".work").read_text() == "work\n"
    assert (machine / ".config/chezmoi/chezmoistate-work.boltdb").is_file()


def test_aggregate_and_per_source_commands_act_on_the_cloned_secondary(machine: Path) -> None:
    assert dotfiles("init").returncode == 0
    (machine / ".work").write_text("drift\n")

    status = dotfiles("status")
    managed = dotfiles("--source", "work", "managed")
    apply = dotfiles("apply", "--force")

    assert status.returncode == 0, status.stderr
    assert apply.returncode == 0, apply.stderr
    assert (machine / ".primary").read_text() == "primary\n"
    assert (machine / ".work").read_text() == "work\n"
    assert ".work" in status.stdout
    assert managed.stdout.split() == [".work"]


def test_scoped_commands_use_the_selected_checkout(machine: Path) -> None:
    assert dotfiles("--source=work", "init").returncode == 0
    assert not (machine / ".primary").exists()
    assert dotfiles("--source", "primary", "apply").returncode == 0
    (machine / ".primary").write_text("local edit")
    (machine / ".work").write_text("drift")
    assert dotfiles("--source=work", "update", "--force").returncode == 0
    assert (machine / ".primary").read_text() == "local edit"
    assert (machine / ".work").read_text() == "work\n"
    assert dotfiles("work", "diff").returncode == 2


@pytest.fixture
def secondary_overlay(machine: Path) -> Path:
    """Two local upstreams with an overlay consumed by the Primary source."""
    root = machine.parent
    primary = root / "repo/managed"
    origin = root / "work-origin"
    (origin / ".chezmoiignore").write_text(".app/settings.json.d\n.app/settings.json.d/**\n")
    overlay = origin / "private_dot_app/settings.json.d/20.json"
    overlay.parent.mkdir(parents=True)
    overlay.write_text('{"theme":"old"}')
    commit(origin, "old")
    git(primary, "clone", "--quiet", str(origin), str(primary.parent / "managed-work"))
    (primary.parent / "tools").symlink_to(_SCRIPT.parents[3] / "tools")
    templates = primary / ".chezmoitemplates"
    templates.mkdir()
    body = "modify_claude_settings.py"
    (templates / body).write_text((_SCRIPT.parents[2] / ".chezmoitemplates" / body).read_text())
    script = primary / "private_dot_app/modify_private_settings.json.tmpl"
    script.parent.mkdir()
    script.write_text('{{- template "modify_claude_settings.py" . -}}')
    base = primary.rename(root / "base")
    git(base, "init", "--quiet")
    commit(base, "base")
    git(root, "clone", "--quiet", str(base), str(primary))
    return overlay


def test_update_applies_fresh_secondary_overlay_in_one_run(
    machine: Path, secondary_overlay: Path
) -> None:
    origin = machine.parent / "work-origin"
    secondary_overlay.write_text('{"theme":"new"}')
    commit(origin, "new")
    result = dotfiles("update", "--force")
    assert result.returncode == 0, result.stderr
    assert json.loads((machine / ".app/settings.json").read_text()) == {"theme": "new"}


@pytest.mark.usefixtures("secondary_overlay")
def test_primary_selection_composes_overlays_without_applying_secondary_targets(
    machine: Path,
) -> None:
    result = dotfiles("--source", "primary", "apply")
    assert result.returncode == 0, result.stderr
    assert json.loads((machine / ".app/settings.json").read_text()) == {"theme": "old"}
    assert not (machine / ".work").exists()


def test_scoped_add_writes_only_the_selected_source(machine: Path) -> None:
    assert dotfiles("--source", "work", "init").returncode == 0
    target = machine / ".new"
    target.write_text("example\n")
    result = dotfiles("--source", "work", "add", str(target))
    assert result.returncode == 0, result.stderr
    assert (machine.parent / "repo/managed-work/dot_new").read_text() == "example\n"
    assert not (machine.parent / "repo/managed/dot_new").exists()
