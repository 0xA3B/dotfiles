"""Tests of the update-nvim-plugins shim and the Pack commands it runs in Neovim.

The shim tests fake nvim and chezmoi. The real-Neovim and real-chezmoi tests check the parts the
fakes assume: that a failed Pack command fails the run, and how chezmoi copies the lockfile.
"""

import json
import os
import re
import shutil
import subprocess
import textwrap
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

_MANAGED = Path(__file__).resolve().parent.parent / "managed"
_SHIM = _MANAGED / "dot_local" / "bin" / "executable_update-nvim-plugins"
_PACK_PLUGIN = _MANAGED / "dot_config" / "nvim" / "plugin" / "pack.lua"
_GIT_ENVIRONMENT = frozendict({"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
_SOURCE_PATH_STUB = 'if [ "$1" = source-path ]; then echo /source/lockfile; fi\n'


@pytest.fixture
def bin_dir(tmp_path: Path) -> Path:
    """Install the shim next to logging stubs for the tools it runs."""
    path = tmp_path / "bin"
    path.mkdir()
    installed = path / "update-nvim-plugins"
    shutil.copyfile(_SHIM, installed)
    installed.chmod(0o755)
    stub(path, "nvim")
    stub(path, "chezmoi", body=_SOURCE_PATH_STUB)
    return path


def stub(bin_dir: Path, name: str, *, body: str = "") -> None:
    """Write a stub that logs its name and arguments, each NUL-terminated, then runs body.

    A record separator ends each call, so the log keeps argument boundaries. The stub uses only
    shell builtins, so the tests can limit PATH to bin_dir and no real tool runs.
    """
    script = bin_dir / name
    script.write_text(
        textwrap.dedent(f"""\
            #!/bin/sh
            printf '%s\\0' "{name}" "$@" >>"$UPDATE_LOG"
            printf '\\036' >>"$UPDATE_LOG"
            """)
        + body
    )
    script.chmod(0o755)


def run_shim(
    bin_dir: Path, tmp_path: Path, environment: Mapping[str, str], *arguments: str
) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
    """Run the shim and return its result with the steps it ran.

    A step is a stub call's argument list. A Neovim call is shortened to ["nvim", <command>] once
    its other arguments are confirmed: headless, one wrapped Pack command, then quit.
    """
    log = tmp_path / "calls.log"
    log.touch()
    result = subprocess.run(  # noqa: S603
        [str(bin_dir / "update-nvim-plugins"), *arguments],
        check=False,
        capture_output=True,
        cwd=tmp_path,
        env={"PATH": str(bin_dir), "UPDATE_LOG": str(log), **environment},
        text=True,
    )
    steps: list[list[str]] = []
    for call in log.read_text().split("\x1e")[:-1]:
        step = call.split("\0")[:-1]
        if step[0] == "nvim":
            headless, flag, lua, *rest = step[1:]
            command = re.search(r"pcall\(vim\.cmd, '(\w+)'\)", lua)
            assert command, lua
            assert (headless, flag, rest) == ("--headless", "-c", ["-c", "qa"])
            step = ["nvim", command[1]]
        steps.append(step)
    return result, steps


@pytest.mark.parametrize(
    ("environment", "config_dir"),
    [
        pytest.param({"XDG_CONFIG_HOME": "{tmp}/xdg config"}, "{tmp}/xdg config", id="xdg"),
        pytest.param({"HOME": "{tmp}/home"}, "{tmp}/home/.config", id="home"),
        pytest.param(
            {"HOME": "{tmp}/home", "XDG_CONFIG_HOME": ""}, "{tmp}/home/.config", id="empty-xdg"
        ),
    ],
)
def test_pins_then_syncs_then_copies_the_lockfile_to_the_source(
    bin_dir: Path, tmp_path: Path, environment: dict[str, str], config_dir: str
) -> None:
    environment = {name: value.format(tmp=tmp_path) for name, value in environment.items()}
    lockfile = f"{config_dir.format(tmp=tmp_path)}/nvim/nvim-pack-lock.json"

    result, steps = run_shim(bin_dir, tmp_path, environment)

    assert result.returncode == 0, result.stderr
    assert steps == [
        ["nvim", "PackPin"],
        ["nvim", "PackSync"],
        ["nvim", "PackCheck"],
        ["chezmoi", "re-add", lockfile],
        ["chezmoi", "source-path", lockfile],
    ]
    assert result.stdout.endswith("Updated /source/lockfile\n")


def test_a_lockfile_chezmoi_cannot_locate_fails_the_run(bin_dir: Path, tmp_path: Path) -> None:
    stub(bin_dir, "chezmoi", body='if [ "$1" = source-path ]; then exit 1; fi\n')

    result, _ = run_shim(bin_dir, tmp_path, {"HOME": str(tmp_path)})

    assert result.returncode == 1
    assert "Updated" not in result.stdout


def test_an_unknown_argument_runs_nothing(bin_dir: Path, tmp_path: Path) -> None:
    result, steps = run_shim(bin_dir, tmp_path, {"HOME": str(tmp_path)}, "--snyc")

    assert result.returncode == 2
    assert steps == []


@pytest.mark.usefixtures("require_chezmoi")
def test_copies_the_live_lockfile_into_a_real_chezmoi_source(bin_dir: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    source_lockfile = tmp_path / "source" / "dot_config" / "nvim" / "nvim-pack-lock.json"
    live_lockfile = home / ".config" / "nvim" / "nvim-pack-lock.json"
    for path, text in ((source_lockfile, "old\n"), (live_lockfile, "new\n")):
        path.parent.mkdir(parents=True)
        path.write_text(text)
    (home / ".config" / "chezmoi").mkdir()
    (home / ".config" / "chezmoi" / "chezmoi.toml").write_text(
        f'sourceDir = "{source_lockfile.parents[2]}"\n'
    )
    chezmoi = shutil.which("chezmoi")
    assert chezmoi is not None
    (bin_dir / "chezmoi").unlink()
    (bin_dir / "chezmoi").symlink_to(chezmoi)

    result, _ = run_shim(bin_dir, tmp_path, {"HOME": str(home)})

    assert result.returncode == 0, result.stderr
    assert source_lockfile.read_text() == "new\n"
    assert result.stdout.endswith(f"Updated {source_lockfile}\n")


class Machine:
    """A plugin repository and a home whose Neovim config installs it with vim.pack.

    update() and sync() run the real shim and Neovim with a fake chezmoi.
    """

    def __init__(self, tmp_path: Path, bin_dir: Path) -> None:
        """Create an empty plugin repository and a config that adds it and the Pack commands."""
        self.origin = tmp_path / "origin"
        self.origin.mkdir()
        self.git("init", "--quiet", "--initial-branch=main")
        self._tmp_path = tmp_path
        self._bin_dir = bin_dir
        (bin_dir / "nvim").unlink()
        self._home = tmp_path / "home"
        self._config = self._home / ".config" / "nvim"
        (self._config / "plugin").mkdir(parents=True)
        shutil.copyfile(_PACK_PLUGIN, self._config / "plugin" / "pack.lua")
        self.declare(f"file://{self.origin}")
        self.lockfile = self._config / "nvim-pack-lock.json"
        # Name every directory Neovim uses, so an inherited XDG variable cannot point a run at
        # the real profile.
        self._environment = _GIT_ENVIRONMENT | {
            "HOME": str(self._home),
            # The shim must act on the managed profile even from another Neovim profile.
            "NVIM_APPNAME": "other",
            "PATH": f"{bin_dir}{os.pathsep}{os.environ['PATH']}",
            "XDG_CONFIG_HOME": str(self._home / ".config"),
            "XDG_DATA_HOME": str(self._home / ".local/share"),
            "XDG_STATE_HOME": str(self._home / ".local/state"),
            "XDG_CACHE_HOME": str(self._home / ".cache"),
        }

    def declare(self, *sources: str) -> None:
        """Write an init.lua that declares and adds the plugins at sources, as the config does."""
        specs = ", ".join(f'"{source}"' for source in sources)
        (self._config / "init.lua").write_text(
            textwrap.dedent(f"""\
                local plugins = {{ {specs} }}
                vim.g.pack_plugins = vim.tbl_map(vim.fs.basename, plugins)
                vim.pack.add(plugins, {{ confirm = false }})
                """)
        )

    def git(self, *args: str, days_old: int | None = None) -> str:
        """Run git in the plugin repository, dating any commit it makes days_old days ago."""
        dates = {}
        if days_old is not None:
            date = (datetime.now(UTC) - timedelta(days=days_old)).isoformat()
            dates = {"GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date}
        identity = ["-c", "user.name=T", "-c", "user.email=t@t.invalid"]
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(self.origin), *identity, *args],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
            env=os.environ | _GIT_ENVIRONMENT | dates,
        ).stdout.strip()

    def commit(self, *, days_old: int) -> str:
        """Add a commit dated days_old days ago and return its hash."""
        self.git("commit", "--quiet", "--allow-empty", "-m", "change", days_old=days_old)
        return self.git("rev-parse", "HEAD")

    def _run(self, *arguments: str) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        return run_shim(self._bin_dir, self._tmp_path, self._environment, *arguments)

    def install(self) -> None:
        """Install the plugin at the repository's newest commit, as a first Neovim start does."""
        result, _ = self._run("--sync")
        assert result.returncode == 0, result.stderr

    def add_machine_local_plugin(self, name: str) -> None:
        """Add a plugin from a file beside the config, outside the declared list."""
        self.git("clone", "--quiet", str(self.origin), str(self._tmp_path / name))
        (self._config / "plugin" / "local.lua").write_text(
            f'vim.pack.add({{ "file://{self._tmp_path / name}" }}, {{ confirm = false }})\n'
        )

    def update(self) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        """Run update-nvim-plugins and return its result with the chezmoi calls it made."""
        return self._run()

    def sync(self) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        """Run update-nvim-plugins --sync and return its result with the chezmoi calls it made."""
        return self._run("--sync")

    def locked_revision(self) -> str:
        """Return the plugin's revision in the lockfile."""
        revision = json.loads(self.lockfile.read_text())["plugins"]["origin"]["rev"]
        assert isinstance(revision, str), revision
        return revision

    def installed_revision(self) -> str:
        """Return the commit the installed plugin has checked out."""
        plugin = self._home / ".local/share/nvim/site/pack/core/opt/origin"
        return subprocess.run(  # noqa: S603
            ["git", "-C", str(plugin), "rev-parse", "HEAD"],  # noqa: S607
            check=True,
            capture_output=True,
            text=True,
        ).stdout.strip()


@pytest.fixture
def machine(tmp_path: Path, bin_dir: Path, require_nvim: None) -> Machine:  # noqa: ARG001
    return Machine(tmp_path, bin_dir)


def test_update_moves_the_plugin_to_the_newest_commit_past_the_cooldown(machine: Machine) -> None:
    machine.commit(days_old=10)
    machine.install()
    cooled = machine.commit(days_old=4)
    machine.commit(days_old=1)

    result, steps = machine.update()

    assert result.returncode == 0, result.stderr
    assert machine.locked_revision() == cooled
    assert machine.installed_revision() == cooled
    assert steps[0] == ["chezmoi", "re-add", str(machine.lockfile)]


def test_update_ignores_a_cooled_commit_that_only_a_recent_merge_brought_in(
    machine: Machine,
) -> None:
    machine.commit(days_old=10)
    machine.install()
    machine.git("switch", "--quiet", "-c", "side")
    machine.commit(days_old=5)
    machine.git("switch", "--quiet", "main")
    cooled = machine.commit(days_old=6)
    machine.git("merge", "--quiet", "--no-ff", "-m", "merge", "side", days_old=1)

    result, _ = machine.update()

    assert result.returncode == 0, result.stderr
    assert machine.locked_revision() == cooled


def test_update_keeps_a_locked_commit_that_is_newer_than_the_cooldown(machine: Machine) -> None:
    machine.commit(days_old=10)
    installed = machine.commit(days_old=1)
    machine.install()

    result, _ = machine.update()

    assert result.returncode == 0, result.stderr
    assert machine.locked_revision() == installed


def test_update_fails_without_copying_when_a_plugin_cannot_be_fetched(machine: Machine) -> None:
    installed = machine.commit(days_old=10)
    machine.install()
    shutil.rmtree(machine.origin)

    result, steps = machine.update()

    assert result.returncode != 0
    assert machine.locked_revision() == installed
    assert steps == []


def test_update_fails_without_copying_when_a_machine_local_plugin_is_in_the_lockfile(
    machine: Machine,
) -> None:
    machine.commit(days_old=10)
    machine.install()
    machine.add_machine_local_plugin("local-only")

    result, steps = machine.update()

    assert result.returncode != 0
    assert "local-only" in result.stderr
    assert steps == []


def test_update_fails_without_copying_when_a_declared_plugin_did_not_install(
    machine: Machine,
) -> None:
    machine.commit(days_old=10)
    machine.install()
    machine.declare(f"file://{machine.origin}", f"file://{machine.origin.parent}/missing")

    result, steps = machine.update()

    assert result.returncode != 0
    assert "missing" in result.stderr
    assert steps == []


def test_sync_checks_out_the_revision_an_applied_lockfile_names(machine: Machine) -> None:
    old = machine.commit(days_old=10)
    machine.install()
    applied = machine.commit(days_old=6)
    # A newer commit past the cooldown, which an update would pin and a sync must leave alone.
    machine.commit(days_old=4)
    machine.lockfile.write_text(machine.lockfile.read_text().replace(old, applied))

    result, steps = machine.sync()

    assert result.returncode == 0, result.stderr
    assert machine.installed_revision() == applied
    assert machine.locked_revision() == applied
    assert steps == []


def test_sync_fails_when_the_locked_revision_cannot_be_checked_out(machine: Machine) -> None:
    installed = machine.commit(days_old=10)
    machine.install()
    unfetched = machine.commit(days_old=4)
    machine.lockfile.write_text(machine.lockfile.read_text().replace(installed, unfetched))
    shutil.rmtree(machine.origin)

    result, _ = machine.sync()

    assert result.returncode != 0
    assert machine.installed_revision() == installed
