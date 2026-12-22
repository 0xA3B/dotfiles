"""Apply each color theme with real chezmoi and check that what the configs name exists."""

import json
import os
import shutil
import subprocess
import tomllib
from collections.abc import Mapping
from pathlib import Path
from typing import Any

import pytest
from support import REPO, skip_unless_ci

pytestmark = pytest.mark.usefixtures("require_chezmoi")

MANAGED = REPO / "managed"
EXTERNALS = MANAGED / ".chezmoiexternal.toml.tmpl"
DATA = tomllib.loads((MANAGED / ".chezmoidata/themes.toml").read_text())
THEMES = sorted(DATA["themes"])
# What each tool's config holds when every value of the selected theme is its own key path.
NAMED_IN = {
    ".claude/settings.json": ["CLAUDE_STATUSLINE_MUTED='claude_statusline_muted' bash ~/"],
    ".codex/config.toml": [
        'theme = "codex.tui"',
        'appearanceDarkCodeThemeId = "codex.code"',
        'accent = "codex.accent"',
        'ink = "codex.ink"',
        'surface = "codex.surface"',
        'diffAdded = "codex.diff_added"',
        'diffRemoved = "codex.diff_removed"',
    ],
    ".config/fish/conf.d/39-theme.fish": [
        'theme choose "fish"',
        'BAT_THEME "bat"',
        'GLOW_STYLE "glow"',
        'vivid_theme "vivid"',
    ],
    ".config/ghostty/config": ['theme = "ghostty"'],
    ".config/nvim/lua/color_theme.lua": ['return "nvim"'],
    ".config/rex/color_theme.lua": ['return "ghostty"'],
    ".config/tmux/tmux.conf": ["themes/example.conf"],
    ".config/zed/settings.json": ['"dark": "zed.dark"', '"light": "zed.light"'],
    ".config/zsh/conf.d/39-theme.zsh": [
        'BAT_THEME="bat"',
        'GLOW_STYLE="glow"',
        'vivid_theme="vivid"',
    ],
    ".gemini/antigravity-cli/settings.json": ['"colorScheme": "antigravity"'],
    ".t3/userdata/settings.json": ['"defaultTheme": "t3"'],
    ".vimrc": ["colorscheme vim"],
    "Library/Application Support/Code/User/settings.json": [
        '"workbench.colorTheme": "vscode.dark"',
        '"workbench.preferredDarkColorTheme": "vscode.dark"',
        '"workbench.preferredLightColorTheme": "vscode.light"',
    ],
}


def chezmoi(root: Path, *args: str, theme: str) -> subprocess.CompletedProcess[str]:
    """Run chezmoi for a personal machine that selects theme, with its files under root."""
    config = root / "chezmoi.toml"
    config.write_text(f'[data]\nwork_machine = false\ncolor_theme = "{theme}"\n')
    return subprocess.run(  # noqa: S603
        [  # noqa: S607
            "chezmoi",
            "--config",
            str(config),
            "--source",
            str(root / "managed"),
            "--destination",
            str(root / "home"),
            "--persistent-state",
            str(root / "state.boltdb"),
            # Apply the macOS targets on Linux too, so CI covers them.
            "--override-data",
            '{"chezmoi":{"os":"darwin"}}',
            *args,
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.fixture
def machine(tmp_path: Path) -> Path:
    """Copy the source state without its externals, which would need the network."""
    shutil.copytree(MANAGED, tmp_path / "managed", ignore=shutil.ignore_patterns(EXTERNALS.name))
    (tmp_path / "tools").symlink_to(REPO / "tools")
    (tmp_path / "home").mkdir()
    return tmp_path


def key_paths(table: Mapping[Any, object], prefix: str = "") -> dict[str, object]:
    """Copy a theme table with each value replaced by its dotted key path."""
    return {
        key: key_paths(value, f"{prefix}{key}.") if isinstance(value, Mapping) else f"{prefix}{key}"
        for key, value in table.items()
    }


def test_every_tool_takes_its_theme_name_from_the_selected_theme(machine: Path) -> None:
    theme = key_paths(DATA["themes"][THEMES[0]])
    (machine / "managed/.chezmoidata/example.json").write_text(
        json.dumps({"themes": {"example": theme}})
    )

    applied = chezmoi(machine, "apply", "--force", "--exclude=scripts", theme="example")

    assert applied.returncode == 0, applied.stderr
    missing = [
        f"{target}: {text}"
        for target, texts in NAMED_IN.items()
        for text in texts
        if text not in (machine / "home" / target).read_text()
    ]
    assert not missing


@pytest.mark.usefixtures("require_nvim")
@pytest.mark.parametrize("rendered", [True, False], ids=["rendered", "missing"])
def test_neovim_loads_a_colorscheme_with_and_without_the_rendered_name(
    tmp_path: Path, *, rendered: bool
) -> None:
    # The plugin update workflow copies this directory without rendering its templates.
    config = tmp_path / ".config/nvim"
    (config / "colors").mkdir(parents=True)
    shutil.copytree(MANAGED / "dot_config/vim", tmp_path / ".config/vim")
    shutil.copy(MANAGED / "dot_config/nvim/init.lua", config)
    names = {theme["nvim"] for theme in DATA["themes"].values()}
    if rendered:
        names = {"example"}
        (config / "lua").mkdir()
        (config / "lua/color_theme.lua").write_text('return "example"\n')
    for name in names:
        (config / f"colors/{name}.lua").write_text(f'vim.g.colors_name = "{name}"\n')

    result = subprocess.run(
        [  # noqa: S607
            "nvim",
            "--headless",
            "--cmd",
            "lua vim.pack.add = function() end",
            "-c",
            "lua io.stdout:write(vim.g.colors_name or 'none')",
            "-c",
            "qa",
        ],
        cwd=tmp_path,  # Outside this repository, whose .nvim.lua asks for trust.
        env=os.environ
        | {
            "HOME": str(tmp_path),
            "NVIM_APPNAME": "nvim",
            "XDG_CONFIG_HOME": str(tmp_path / ".config"),
            "XDG_DATA_HOME": str(tmp_path / "data"),
            "XDG_STATE_HOME": str(tmp_path / "state"),
            "XDG_CACHE_HOME": str(tmp_path / "cache"),
        },
        capture_output=True,
        text=True,
        check=True,
    )

    assert result.stderr == ""
    assert result.stdout in names


@pytest.mark.parametrize("theme", THEMES)
def test_configs_name_only_theme_files_that_an_apply_installs(machine: Path, theme: str) -> None:
    home = machine / "home"
    applied = chezmoi(machine, "apply", "--force", "--exclude=scripts", theme=theme)
    assert applied.returncode == 0, applied.stderr
    externals = chezmoi(machine, "execute-template", "--file", str(EXTERNALS), theme=theme)
    assert externals.returncode == 0, externals.stderr
    downloads = tomllib.loads(externals.stdout)

    data = DATA["themes"][theme]
    t3 = json.loads((home / ".t3/userdata/settings.json").read_text())["defaultTheme"]
    for path in (
        f".t3/userdata/themes/{t3}.json",
        f".config/fish/themes/{data['fish']}.theme",
        f".config/tmux/themes/{theme}.conf",
    ):
        assert (home / path).is_file() or path in downloads, path


@pytest.mark.parametrize("theme", THEMES)
@pytest.mark.parametrize("shell", ["fish", "zsh"])
def test_the_rendered_shell_theme_parses(machine: Path, theme: str, shell: str) -> None:
    # The lint hooks skip templates, so check the rendered file here.
    if shutil.which(shell) is None:
        skip_unless_ci(f"{shell} is not on PATH")
    source = machine / f"managed/dot_config/{shell}/conf.d/39-theme.{shell}.tmpl"
    rendered = chezmoi(machine, "execute-template", "--file", str(source), theme=theme)
    assert rendered.returncode == 0, rendered.stderr
    script = machine / f"theme.{shell}"
    script.write_text(rendered.stdout)
    subprocess.run([shell, "--no-execute" if shell == "fish" else "-n", str(script)], check=True)  # noqa: S603


def test_an_unknown_theme_stops_the_apply(machine: Path) -> None:
    result = chezmoi(
        machine, "apply", "--force", "--exclude=scripts", str(machine / "home/.vimrc"), theme="nope"
    )

    assert result.returncode != 0
    assert not (machine / "home/.vimrc").exists()


@pytest.mark.parametrize("answer", [*THEMES, None])
def test_init_records_the_chosen_theme_or_the_default(tmp_path: Path, answer: str | None) -> None:
    config = tmp_path / "chezmoi.toml"
    config.write_text("")
    choice = ["--promptChoice", f"Color theme={answer}"] if answer is not None else []
    result = subprocess.run(  # noqa: S603
        [  # noqa: S607
            "chezmoi",
            "--config",
            str(config),
            "--source",
            str(MANAGED),
            "execute-template",
            "--init",
            "--no-tty",
            "--promptBool",
            "Is this a work machine?=false",
            *choice,
            "--file",
            str(MANAGED / ".chezmoi.toml.tmpl"),
        ],
        input="\n",
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert tomllib.loads(result.stdout)["data"]["color_theme"] == (answer or DATA["color_theme"])
