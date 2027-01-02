"""Check editor settings across repeated applies and changes to a Managed overlay."""

import json
import shutil
import subprocess
from pathlib import Path

import pytest
from chezmoi_modify.jsonc import merge_jsonc_overlay
from support import REPO

VSCODE = "private_Library/private_Application Support/private_Code/User"


@pytest.mark.usefixtures("require_chezmoi")
def test_vscode_uses_mise_neovim_on_macos(tmp_path: Path) -> None:
    # The Modify script runs a nested chezmoi that doesn't inherit apply's --override-data.
    source = REPO / "managed"
    rendered = subprocess.run(  # noqa: S603
        [  # noqa: S607
            "chezmoi",
            "--source",
            str(source),
            "--config",
            str(tmp_path / "chezmoi.toml"),
            "--override-data",
            json.dumps({"chezmoi": {"os": "darwin", "homeDir": str(tmp_path)}}),
            "execute-template",
            "--file",
            str(source / VSCODE / "settings.managed.jsonc.tmpl"),
        ],
        check=True,
        capture_output=True,
        text=True,
    )
    settings = json.loads(merge_jsonc_overlay("", rendered.stdout).text)
    assert settings["vim.neovimPath"] == str(tmp_path / ".local/share/mise/shims/nvim")


@pytest.mark.usefixtures("require_chezmoi")
@pytest.mark.parametrize("editor", ["zed", "vscode"])
def test_editor_settings_preserve_local_preferences(tmp_path: Path, editor: str) -> None:
    source = tmp_path / "managed"
    home = tmp_path / "home"
    if editor == "zed":
        directory = "dot_config/zed"
        target = home / ".config/zed"
    else:
        directory = VSCODE
        target = home / "Library/Application Support/Code/User"

    (tmp_path / "tools").symlink_to(REPO / "tools")
    shutil.copytree(REPO / "managed" / directory, source / directory)
    for name in (".chezmoidata", ".chezmoitemplates"):
        shutil.copytree(REPO / "managed" / name, source / name)
    shutil.copy(REPO / "managed/.chezmoiignore.tmpl", source)
    config = tmp_path / "chezmoi.toml"
    config.write_text("[data]\nwork_machine = false\n")
    target.mkdir(parents=True)
    (source / directory / "settings.remove.jsonc").write_text('{"old":"dark"}')
    settings = target / "settings.json"
    overlay = source / directory / "settings.managed.jsonc.tmpl"
    settings.write_text(
        '{"local": "→", "old":"dark", // keep this preference\n'
        '"example":{"local":true,"enabled":false,"servers":["old"]},}'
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
        for name in result["auto_install_extensions"]:
            assert result["auto_update_extensions"][name] is False
        assert json.loads((target / "keymap.json").read_text())
    subprocess.run(command, check=True)  # noqa: S603
    assert settings.read_text() == first

    # Use a synthetic Managed overlay so the merge assertions survive changes to editor defaults.
    overlay.write_text('{"example":{"enabled":true,"servers":["new"]}}')
    subprocess.run(command, check=True)  # noqa: S603
    assert json.loads(settings.read_text())["example"] == {
        "local": True,
        "enabled": True,
        "servers": ["new"],
    }
