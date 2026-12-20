"""Apply npmrc settings in an isolated home with real chezmoi."""

import shutil
import subprocess
from pathlib import Path

import pytest
from support import REPO


@pytest.mark.usefixtures("require_chezmoi")
def test_npmrc_retires_settings_without_installing_the_inputs(tmp_path: Path) -> None:
    source = tmp_path / "managed"
    home = tmp_path / "home"
    home.mkdir()
    (tmp_path / "tools").symlink_to(REPO / "tools")
    source.mkdir()
    for name in (".chezmoiignore.tmpl", "modify_private_dot_npmrc", "dot_npmrc.managed"):
        shutil.copy(REPO / "managed" / name, source)
    (source / "dot_npmrc.remove").write_text("old=true\n")
    (home / ".npmrc").write_text("old=true\nlocal=true\n")
    config = tmp_path / "chezmoi.toml"
    config.write_text("[data]\nwork_machine = false\n")
    command = [
        "chezmoi",
        "--source",
        str(source),
        "--destination",
        str(home),
        "--config",
        str(config),
        "--persistent-state",
        str(tmp_path / "state.boltdb"),
        "apply",
        "--force",
    ]
    for _ in range(2):
        subprocess.run(command, check=True)  # noqa: S603
        assert "old=true" not in (home / ".npmrc").read_text()
        assert "local=true" in (home / ".npmrc").read_text()
        assert not (home / ".npmrc.remove").exists()
