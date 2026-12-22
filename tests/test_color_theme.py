"""Apply each color theme with real chezmoi and check that what the configs name exists."""

import json
import shutil
import subprocess
import tomllib
from pathlib import Path

import pytest
from support import REPO

pytestmark = pytest.mark.usefixtures("require_chezmoi")

MANAGED = REPO / "managed"
EXTERNALS = MANAGED / ".chezmoiexternal.toml.tmpl"
THEMES = sorted(tomllib.loads((MANAGED / ".chezmoidata/themes.toml").read_text())["themes"])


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


@pytest.mark.parametrize("theme", THEMES)
def test_configs_name_only_theme_files_that_an_apply_installs(machine: Path, theme: str) -> None:
    home = machine / "home"
    applied = chezmoi(machine, "apply", "--force", "--exclude=scripts", theme=theme)
    assert applied.returncode == 0, applied.stderr
    externals = chezmoi(machine, "execute-template", "--file", str(EXTERNALS), theme=theme)
    assert externals.returncode == 0, externals.stderr
    downloads = tomllib.loads(externals.stdout)

    data = tomllib.loads((MANAGED / ".chezmoidata/themes.toml").read_text())["themes"][theme]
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
        pytest.skip(f"{shell} is not on PATH")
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


@pytest.mark.parametrize("theme", THEMES)
def test_init_offers_every_theme_and_records_the_choice(tmp_path: Path, theme: str) -> None:
    config = tmp_path / "chezmoi.toml"
    config.write_text("")
    result = subprocess.run(  # noqa: S603
        [  # noqa: S607
            "chezmoi",
            "--config",
            str(config),
            "--source",
            str(MANAGED),
            "execute-template",
            "--init",
            "--promptBool",
            "Is this a work machine?=false",
            "--promptChoice",
            f"Color theme={theme}",
            "--file",
            str(MANAGED / ".chezmoi.toml.tmpl"),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert result.returncode == 0, result.stderr
    assert tomllib.loads(result.stdout)["data"]["color_theme"] == theme
