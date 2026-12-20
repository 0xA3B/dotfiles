"""Apply the editor settings twice in an isolated home with real chezmoi."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from support import REPO


@pytest.mark.usefixtures("require_chezmoi")
@pytest.mark.parametrize("editor", ["zed", "vscode"])
def test_editor_settings_preserve_local_preferences(tmp_path: Path, editor: str) -> None:
    source = tmp_path / "managed"
    home = tmp_path / "home"
    if editor == "zed":
        directory = "dot_config/zed"
        target = home / ".config/zed"
    else:
        directory = "private_Library/private_Application Support/private_Code/User"
        target = home / "Library/Application Support/Code/User"

    (tmp_path / "tools").symlink_to(REPO / "tools")
    shutil.copytree(REPO / "managed" / directory, source / directory)
    shutil.copytree(REPO / "managed/.chezmoitemplates", source / ".chezmoitemplates")
    shutil.copy(REPO / "managed/.chezmoiignore.tmpl", source)
    config = tmp_path / "chezmoi.toml"
    config.write_text("[data]\nwork_machine = false\n")
    target.mkdir(parents=True)
    (source / directory / "settings.remove.jsonc").write_text('{"old":"dark"}')
    settings = target / "settings.json"
    settings.write_text(
        '{"local": "→", "old":"dark", // keep this preference\n'
        '"auto_update_extensions":{"html":true,"local":false},"vim_mode":false,'
        '"languages":{"Python":{"language_servers":["basedpyright"]}},}'
    )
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
        "--override-data",
        '{"chezmoi":{"os":"darwin"}}',
        "apply",
        "--force",
    ]
    subprocess.run(command, check=True)  # noqa: S603
    first = settings.read_text()
    result = json.loads(first)
    assert result["local"] == "→"
    assert r"\u2192" in first
    assert "old" not in result
    assert not (target / "settings.remove.jsonc").exists()
    assert not (target / "settings.managed.jsonc").exists()
    if editor == "zed":
        assert result["vim_mode"] is True
        assert result["auto_update_extensions"]["local"] is False
        assert result["auto_install_extensions"]["catppuccin"] is True
        assert result["auto_update_extensions"]["html"] is False
        for name in result["auto_install_extensions"]:
            assert result["auto_update_extensions"][name] is False
        servers = result["languages"]["Python"]["language_servers"]
        assert "ty" in servers
        assert "ruff" in servers
        assert "basedpyright" not in servers
        assert json.loads((target / "keymap.json").read_text())
    else:
        assert result["vim.leader"] == "<space>"
    subprocess.run(command, check=True)  # noqa: S603
    assert settings.read_text() == first
