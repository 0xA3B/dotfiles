"""Behavior of the dotfiles wrapper, which applies the primary and secondary chezmoi sources.

Quoted requirements come from the multi-source design handoff; docs/adr/0001 records the
decision.
A fake subprocess.run stands in for chezmoi and git, so a test can fail one source and check
the exact commands each verb runs; test_dotfiles_chezmoi.py checks the fake against a real chezmoi.
"""

import json
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from support import load_script

dotfiles = load_script("dotfiles")

URL = "https://git.example.invalid/dotfiles-work.git"


class _FakeTools:
    """Stand-in for chezmoi and git that records every mutating call.

    Calls name their source by the --source checkout, or "primary" without one.
    """

    def __init__(self, root: Path, data: dict[str, object]) -> None:
        self.root = root
        self.data = data
        self.data_after_init: dict[str, object] | None = None
        self.exit_codes: dict[str, int] = {}
        self.clone_files: dict[str, str] = {}
        self.clone_exit = 0
        self.pulled_files: dict[str, dict[str, str]] = {}
        self.calls: list[list[str]] = []

    def __call__(
        self, command: Sequence[str], **_kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        args = list(command)
        if args == ["chezmoi", "source-path"]:
            return subprocess.CompletedProcess(args, 0, f"{self.root / 'managed'}\n", "")
        if args == ["chezmoi", "data", "--format", "json"]:
            return subprocess.CompletedProcess(args, 0, json.dumps(self.data), "")
        self.calls.append(args)
        if args[:2] == ["git", "clone"]:
            if self.clone_exit == 0:
                checkout = Path(args[-1])
                (checkout / ".git").mkdir(parents=True)
                for name, text in self.clone_files.items():
                    (checkout / name).write_text(text)
            return subprocess.CompletedProcess(args, self.clone_exit)
        # chezmoi takes the last --source, so the fake does too.
        sources = [arg.removeprefix("--source=") for arg in args if arg.startswith("--source=")]
        source = Path(sources[-1]).name.removeprefix("managed-") if sources else "primary"
        if source == "primary" and args[1] == "init" and self.data_after_init is not None:
            self.data = self.data_after_init
        if args[1] == "update":
            for name, text in self.pulled_files.get(source, {}).items():
                (self.root / f"managed-{source}" / name).write_text(text)
        return subprocess.CompletedProcess(args, self.exit_codes.get(source, 0))


@pytest.fixture
def config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    config = tmp_path / "config"
    monkeypatch.setenv("XDG_CONFIG_HOME", str(config))
    return config


@pytest.fixture
def repo(tmp_path: Path) -> Path:
    root = tmp_path / "repo"
    (root / "managed").mkdir(parents=True)
    return root


def checkout(repo: Path, name: str) -> Path:
    path = repo / f"managed-{name}"
    (path / ".git").mkdir(parents=True)
    return path


@pytest.fixture
def tools(repo: Path, config_home: Path, monkeypatch: pytest.MonkeyPatch) -> _FakeTools:
    del config_home
    fake = _FakeTools(repo, {"dotfiles_sources": {"work": URL}})
    monkeypatch.setattr(subprocess, "run", fake)
    return fake


def secondary(repo: Path, config_home: Path, name: str, *args: str) -> list[str]:
    return [
        "chezmoi",
        *args,
        f"--persistent-state={config_home / 'chezmoi' / f'chezmoistate-{name}.boltdb'}",
        f"--source={repo / f'managed-{name}'}",
    ]


def test_apply_runs_primary_then_each_secondary_with_its_own_source_and_state(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    # "chezmoi --source <repo>/managed-<name> --persistent-state
    # ~/.config/chezmoi/chezmoistate-<name>.boltdb"; "primary first".
    checkout(repo, "work")

    assert dotfiles.main(["apply"]) == 0

    assert tools.calls == [["chezmoi", "apply"], secondary(repo, config_home, "work", "apply")]


def test_aggregate_verbs_forward_flags_to_every_source(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    # "Aggregate verbs init, update, apply, diff, status: forward flags (-n, -v, ...)".
    checkout(repo, "work")

    assert dotfiles.main(["apply", "-n", "--verbose", "--force"]) == 0

    assert tools.calls == [
        ["chezmoi", "apply", "-n", "--verbose", "--force"],
        secondary(repo, config_home, "work", "apply", "-n", "--verbose", "--force"),
    ]


@pytest.mark.parametrize("arg", ["~/.gitconfig", "--exclude=scripts", "-nv", "-Dnone"], ids=str)
def test_aggregate_verbs_reject_other_arguments(
    tools: _FakeTools, repo: Path, arg: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # "reject positional target paths". Other flags may take values or differ by subcommand.
    checkout(repo, "work")

    assert dotfiles.main(["apply", "-n", arg, "--bad"]) == 2

    assert tools.calls == []
    err = capsys.readouterr().err
    assert f"got {arg!r}" in err
    assert "dotfiles --source <source>" in err


def test_secondaries_run_alphabetically_after_primary(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    # "run primary then secondaries alphabetically".
    tools.data = {"dotfiles_sources": {"work": URL, "alpha": URL}}
    checkout(repo, "work")
    checkout(repo, "alpha")

    assert dotfiles.main(["status"]) == 0

    assert tools.calls == [
        ["chezmoi", "status"],
        secondary(repo, config_home, "alpha", "status"),
        secondary(repo, config_home, "work", "status"),
    ]


@pytest.mark.parametrize("data", [{}, {"dotfiles_sources": {}}], ids=["no-key", "no-sources"])
def test_machine_without_secondary_sources_runs_primary_only(
    tools: _FakeTools, data: dict[str, object]
) -> None:
    tools.data = data

    assert dotfiles.main(["apply"]) == 0

    assert tools.calls == [["chezmoi", "apply"]]


def test_checkout_without_active_entry_is_skipped_with_a_warning(
    tools: _FakeTools, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # "A source is active when its URL is non-empty." "Warn about a managed-* checkout with no
    # active entry and skip it."
    tools.data = {"dotfiles_sources": {"work": ""}}
    checkout(repo, "work")
    checkout(repo, "old")

    assert dotfiles.main(["apply"]) == 0

    assert tools.calls == [["chezmoi", "apply"]]
    err = capsys.readouterr().err
    assert "dotfiles: skipping managed-old: no active dotfiles_sources entry" in err
    assert "dotfiles: skipping managed-work: no active dotfiles_sources entry" in err


@pytest.mark.parametrize(
    ("verb", "flags"),
    [("init", []), ("update", ["--apply=false"]), ("apply", [])],
    ids=["init", "update", "apply"],
)
def test_mutating_verb_stops_when_primary_fails(
    tools: _FakeTools, repo: Path, verb: str, flags: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    # "init, update, apply: if primary fails, stop, run no secondary, exit nonzero".
    checkout(repo, "work")
    tools.exit_codes["primary"] = 1

    assert dotfiles.main([verb]) == 1

    assert tools.calls == [["chezmoi", verb, *flags]]
    assert capsys.readouterr().err.splitlines()[-1] == f"dotfiles: primary: {verb} failed (exit 1)"


def test_failed_primary_init_clones_nothing(tools: _FakeTools) -> None:
    # "init, update, apply: if primary fails, stop, run no secondary".
    tools.exit_codes["primary"] = 1

    assert dotfiles.main(["init"]) == 1

    assert tools.calls == [["chezmoi", "init"]]


def test_failing_secondary_does_not_stop_the_others(
    tools: _FakeTools, repo: Path, config_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # "A failing secondary does not stop the others." "Every run that had failures ends with one
    # summary line per failed source, such as `dotfiles: work: update failed (exit 1)`".
    tools.data = {"dotfiles_sources": {"work": URL, "alpha": URL}}
    checkout(repo, "work")
    checkout(repo, "alpha")
    tools.exit_codes["alpha"] = 3

    assert dotfiles.main(["update"]) == 1

    assert tools.calls == [
        ["chezmoi", "update", "--apply=false"],
        secondary(repo, config_home, "alpha", "update", "--apply=false"),
        secondary(repo, config_home, "work", "update", "--apply=false"),
    ]
    assert capsys.readouterr().err.splitlines()[-1] == "dotfiles: alpha: update failed (exit 3)"


@pytest.mark.parametrize("verb", ["diff", "status"])
def test_read_only_verb_continues_past_primary_failure(
    tools: _FakeTools, repo: Path, config_home: Path, verb: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # "diff, status: read-only, so continue past any failure."
    checkout(repo, "work")
    tools.exit_codes["primary"] = 1
    tools.exit_codes["work"] = 1

    assert dotfiles.main([verb]) == 1

    assert tools.calls == [["chezmoi", verb], secondary(repo, config_home, "work", verb)]
    assert capsys.readouterr().err.splitlines()[-2:] == [
        f"dotfiles: primary: {verb} failed (exit 1)",
        f"dotfiles: work: {verb} failed (exit 1)",
    ]


@pytest.mark.parametrize("verb", ["apply", "diff", "status"])
def test_active_source_without_checkout_fails_and_points_at_init(
    tools: _FakeTools, verb: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert dotfiles.main([verb]) == 1

    assert tools.calls == [["chezmoi", verb]]
    assert capsys.readouterr().err.splitlines()[-1] == (
        f"dotfiles: work: {verb} failed (not cloned; run dotfiles init)"
    )


@pytest.mark.parametrize("fmt", ["toml", "yaml", "json", "jsonc"])
def test_secondary_shipping_a_config_template_is_refused(
    tools: _FakeTools, repo: Path, fmt: str, capsys: pytest.CaptureFixture[str]
) -> None:
    # "refuse to run any verb or passthrough against a secondary source whose root contains
    # .chezmoi.<format>.tmpl (toml, yaml, json, jsonc), with an error naming the file."
    (checkout(repo, "work") / f".chezmoi.{fmt}.tmpl").write_text("")

    assert dotfiles.main(["apply"]) == 1

    assert tools.calls == [["chezmoi", "apply"]]
    err = capsys.readouterr().err
    assert f"managed-work/.chezmoi.{fmt}.tmpl" in err
    assert err.splitlines()[-1] == f"dotfiles: work: apply failed (ships .chezmoi.{fmt}.tmpl)"


def test_init_reads_sources_after_primary_init_then_clones_and_applies(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    # "run chezmoi init (no args; picks up new *Once prompts) ... Then for each active source
    # without <dir>/.git: git clone <url> <dir>, run the config-template guard, then
    # chezmoi --source <dir> --persistent-state <state> apply".
    tools.data = {}
    tools.data_after_init = {"dotfiles_sources": {"work": URL}}

    assert dotfiles.main(["init"]) == 0

    assert tools.calls == [
        ["chezmoi", "init"],
        ["git", "clone", "--", URL, str(repo / "managed-work")],
        secondary(repo, config_home, "work", "apply"),
    ]


def test_init_is_idempotent(tools: _FakeTools, repo: Path) -> None:
    # "Idempotent: a second run prompts and clones nothing."
    checkout(repo, "work")

    assert dotfiles.main(["init"]) == 0

    assert tools.calls == [["chezmoi", "init"]]


def test_init_retries_a_clone_that_left_an_empty_directory(tools: _FakeTools, repo: Path) -> None:
    # "A failed chezmoi init clone leaves an empty directory; test for <dir>/.git".
    (repo / "managed-work").mkdir()

    assert dotfiles.main(["init"]) == 0

    assert ["git", "clone", "--", URL, str(repo / "managed-work")] in tools.calls


def test_init_guards_a_fresh_clone_before_applying_it(
    tools: _FakeTools, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # "Do not use chezmoi init --apply <url>: it would render a shipped config template before
    # the guard runs."
    tools.clone_files = {".chezmoi.toml.tmpl": ""}

    assert dotfiles.main(["init"]) == 1

    assert tools.calls == [
        ["chezmoi", "init"],
        ["git", "clone", "--", URL, str(repo / "managed-work")],
    ]
    assert capsys.readouterr().err.splitlines()[-1] == (
        "dotfiles: work: init failed (ships .chezmoi.toml.tmpl)"
    )


def test_failed_clone_is_reported(tools: _FakeTools, capsys: pytest.CaptureFixture[str]) -> None:
    tools.clone_exit = 128

    assert dotfiles.main(["init"]) == 1

    assert capsys.readouterr().err.splitlines()[-1] == (
        "dotfiles: work: init failed (clone exit 128)"
    )


def test_update_clones_missing_sources_then_updates_every_source(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    # "update runs the clone step before updating."
    tools.data = {"dotfiles_sources": {"work": URL, "alpha": URL}}
    checkout(repo, "alpha")

    assert dotfiles.main(["update", "-v"]) == 0

    assert tools.calls == [
        ["chezmoi", "update", "-v", "--apply=false"],
        secondary(repo, config_home, "alpha", "update", "-v", "--apply=false"),
        ["git", "clone", "--", URL, str(repo / "managed-work")],
        secondary(repo, config_home, "work", "update", "-v", "--apply=false"),
        ["chezmoi", "apply", "-v"],
        secondary(repo, config_home, "alpha", "apply", "-v"),
        secondary(repo, config_home, "work", "apply", "-v"),
    ]


def test_passthrough_sets_source_and_state_only(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    checkout(repo, "work")

    assert dotfiles.main(["--source", "work", "diff", "~/.config/fish/work/env.fish"]) == 0

    assert tools.calls == [
        secondary(repo, config_home, "work", "diff", "~/.config/fish/work/env.fish")
    ]


def test_passthrough_runs_the_config_template_guard(
    tools: _FakeTools, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (checkout(repo, "work") / ".chezmoi.jsonc.tmpl").write_text("")

    assert dotfiles.main(["--source", "work", "apply"]) == 1

    assert tools.calls == []
    assert "managed-work/.chezmoi.jsonc.tmpl" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["work", "diff"], "--source"),
        (["private", "apply"], "--source"),
        (["add", "file"], "--source"),
        (["--source"], "usage"),
        (["--sour", "primary", "apply"], "usage"),
        (["--source=work", "--source=primary", "apply"], "usage"),
        (["--source", "work", "apply", "--", "--verbose"], "refusing --"),
        (["--source=", "status"], "invalid source name"),
        (["--source", "work"], "usage"),
        (["--source", "primary", "-1"], "usage"),
        (["--source", "work", "purge"], "refusing purge"),
        (["--source", "primary", "purge"], "refusing purge"),
        (["--source", "work", "init", "--purge"], "--purge"),
        (["--source", "work", "apply", "--", "--source=/elsewhere"], "refusing --"),
        (["--source", "work", "apply", "--init"], "refusing --init"),
        (["--source", "work", "apply", "--init=true"], "refusing --init"),
        (["--source", "work", "--source", "primary", "apply"], "usage"),
        (["--source", "missing", "apply"], "inactive"),
        (["--source", "../managed-work", "apply"], "invalid source name"),
        (["--source", "work/../x", "apply"], "invalid source name"),
        (["--source", "work.x", "apply"], "invalid source name"),
        ([], "usage"),
    ],
)
def test_passthrough_usage_errors(
    tools: _FakeTools, repo: Path, argv: list[str], message: str, capsys: pytest.CaptureFixture[str]
) -> None:
    checkout(repo, "work")

    assert dotfiles.main(argv) == 2

    assert tools.calls == []
    assert message in capsys.readouterr().err


@pytest.mark.parametrize("name", ["../x", "work/../x"])
def test_registry_name_that_escapes_the_repo_fails_that_source(
    tools: _FakeTools, name: str, capsys: pytest.CaptureFixture[str]
) -> None:
    tools.data = {"dotfiles_sources": {name: URL}}

    assert dotfiles.main(["apply"]) == 1

    assert tools.calls == [["chezmoi", "apply"]]
    assert capsys.readouterr().err.splitlines()[-1] == (
        f"dotfiles: {name}: apply failed (invalid source name)"
    )


@pytest.mark.parametrize("args", [["-h"], ["--help"], ["--source", "primary", "--help"]])
def test_help_prints_usage(
    tools: _FakeTools, args: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    assert dotfiles.main(args) == 0

    assert tools.calls == []
    help_text = capsys.readouterr().out
    assert "usage: dotfiles" in help_text
    assert "--source NAME" in help_text
    assert "sources" in help_text


def test_scoped_command_keeps_chezmoi_help_and_flags(tools: _FakeTools) -> None:
    assert dotfiles.main(["--source=primary", "diff", "--help", "-v"]) == 0
    assert tools.calls == [["chezmoi", "diff", "--help", "-v"]]


@pytest.mark.parametrize("flag", ["-n", "--dry-run"])
def test_init_dry_run_skips_cloning(
    tools: _FakeTools, flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert dotfiles.main(["init", flag]) == 0
    assert tools.calls == [["chezmoi", "init", flag]]
    assert "dotfiles: work: dry run skips cloning managed-work" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["-n", "--dry-run"])
def test_update_dry_run_skips_cloning_and_applying_missing_checkouts(
    tools: _FakeTools, flag: str, capsys: pytest.CaptureFixture[str]
) -> None:
    assert dotfiles.main(["update", flag]) == 0
    assert tools.calls == [
        ["chezmoi", "update", flag, "--apply=false"],
        ["chezmoi", "apply", flag],
    ]
    assert "dotfiles: work: dry run skips cloning managed-work" in capsys.readouterr().err


def test_init_forwards_flags_to_the_fresh_clone_apply(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    assert dotfiles.main(["init", "-v", "--force"]) == 0

    assert tools.calls == [
        ["chezmoi", "init", "-v", "--force"],
        ["git", "clone", "--", URL, str(repo / "managed-work")],
        secondary(repo, config_home, "work", "apply", "-v", "--force"),
    ]


def test_passthrough_returns_chezmoi_exit_code(tools: _FakeTools, repo: Path) -> None:
    checkout(repo, "work")
    tools.exit_codes["work"] = 3

    assert dotfiles.main(["--source", "work", "apply"]) == 3


def test_missing_chezmoi_is_reported(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def missing(args: list[str], **_kwargs: object) -> None:
        raise FileNotFoundError(2, "No such file or directory", args[0])

    monkeypatch.setattr(subprocess, "run", missing)

    assert dotfiles.main(["apply"]) == 127

    assert capsys.readouterr().err.strip() == "dotfiles: chezmoi was not found on PATH"


def test_failed_registry_query_is_reported(
    tools: _FakeTools, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def failing_data(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if args[:2] == ["chezmoi", "data"]:
            if kwargs.get("check"):
                raise subprocess.CalledProcessError(1, args, "", "chezmoi: config error\n")
            return subprocess.CompletedProcess(args, 1, "", "chezmoi: config error\n")
        return tools(args, **kwargs)

    monkeypatch.setattr(subprocess, "run", failing_data)

    assert dotfiles.main(["apply"]) == 1

    assert capsys.readouterr().err.strip() == (
        "dotfiles: chezmoi data --format json failed: chezmoi: config error"
    )


def test_failed_apply_after_a_fresh_clone_points_at_apply(
    tools: _FakeTools, capsys: pytest.CaptureFixture[str]
) -> None:
    # A rerun of init skips the existing checkout, so only apply recovers it.
    tools.exit_codes["work"] = 1

    assert dotfiles.main(["init"]) == 1

    assert capsys.readouterr().err.splitlines()[-1] == (
        "dotfiles: work: init failed (apply exit 1; fix it, then run dotfiles apply)"
    )


@pytest.mark.parametrize(
    "override",
    [
        ["--source=/elsewhere"],
        ["-S", "/elsewhere"],
        ["--persistent-state=x.boltdb"],
        ["--config=other"],
        ["-vcother"],
        ["-vS/elsewhere"],
    ],
    ids=["long", "short", "state", "config", "short-config", "short-source"],
)
@pytest.mark.parametrize("name", ["primary", "work"])
def test_cannot_override_selection(
    tools: _FakeTools, repo: Path, name: str, override: list[str]
) -> None:
    checkout(repo, "work")
    assert dotfiles.main(["--source", name, "apply", *override]) == 2
    assert tools.calls == []


def test_primary_uses_default_state(tools: _FakeTools) -> None:
    assert dotfiles.main(["--source=primary", "diff", "~/.gitconfig"]) == 0
    assert tools.calls == [["chezmoi", "diff", "~/.gitconfig"]]


def test_scoped_init_only_clones_the_selected_source(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    tools.data = {"dotfiles_sources": {"private": URL, "work": URL}}
    assert dotfiles.main(["--source", "private", "init"]) == 0
    assert tools.calls == [
        ["git", "clone", "--", URL, str(repo / "managed-private")],
        secondary(repo, config_home, "private", "apply"),
    ]
    tools.calls.clear()
    assert dotfiles.main(["--source=private", "init"]) == 0
    assert tools.calls == []


def test_scoped_update_checks_the_pulled_checkout_before_apply(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    checkout(repo, "work")
    tools.pulled_files["work"] = {".chezmoi.toml.tmpl": ""}
    assert dotfiles.main(["--source=work", "update"]) == 1
    assert tools.calls == [secondary(repo, config_home, "work", "update", "--apply=false")]


def test_inactive_checkout_cannot_be_selected(tools: _FakeTools, repo: Path) -> None:
    checkout(repo, "old")
    tools.data = {"dotfiles_sources": {"old": ""}}
    assert dotfiles.main(["--source=old", "status"]) == 2
    assert tools.calls == []


def test_source_names_exclude_urls_and_inactive_entries(
    tools: _FakeTools, capsys: pytest.CaptureFixture[str]
) -> None:
    tools.data = {"dotfiles_sources": {"work": URL, "private": URL, "old": ""}}
    assert dotfiles.main(["sources"]) == 0
    assert capsys.readouterr().out.splitlines() == ["primary", "private", "work"]


def test_config_template_under_chezmoiroot_is_refused(
    tools: _FakeTools, repo: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # chezmoi reads the config template from the directory that .chezmoiroot names.
    source = checkout(repo, "work")
    (source / ".chezmoiroot").write_text("home\n")
    (source / "home").mkdir()
    (source / "home" / ".chezmoi.toml.tmpl").write_text("")

    assert dotfiles.main(["--source", "work", "apply"]) == 1

    assert tools.calls == []
    assert "managed-work/home/.chezmoi.toml.tmpl" in capsys.readouterr().err


@pytest.mark.parametrize(
    ("name", "value"),
    [(".chezmoiroot", "../managed"), (".chezmoiroot", "/"), (".chezmoi.toml.tmpl", "")],
    ids=["traversal", "absolute", "config-template"],
)
def test_update_checks_newly_pulled_source_before_any_apply(
    tools: _FakeTools, repo: Path, name: str, value: str
) -> None:
    checkout(repo, "work")
    tools.pulled_files["work"] = {name: value}
    assert dotfiles.main(["update"]) == 1
    assert [command[1] for command in tools.calls] == ["update", "update"]


def test_update_refuses_symlinked_checkout_before_pull(tools: _FakeTools, repo: Path) -> None:
    (repo / "managed-work").symlink_to(checkout(repo, "other"))
    assert dotfiles.main(["update"]) == 1
    assert tools.calls == [["chezmoi", "update", "--apply=false"]]


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        ("outside", "unsafe source root"),
        ("linked-marker", "unsafe .chezmoiroot"),
        ("missing", "cannot resolve source root"),
        ("top-level-template", "ships .chezmoi.toml.tmpl"),
    ],
)
def test_update_refuses_an_unsafe_checkout_before_pull(
    tools: _FakeTools, repo: Path, kind: str, reason: str, capsys: pytest.CaptureFixture[str]
) -> None:
    work = checkout(repo, "work")
    marker = work / ".chezmoiroot"
    if kind == "linked-marker":
        (repo / "external").write_text(".")
        marker.symlink_to(repo / "external")
    else:
        marker.write_text("home")
        if kind == "outside":
            (work / "home").symlink_to(repo / "managed")
        elif kind == "top-level-template":
            (work / "home").mkdir()
            (work / ".chezmoi.toml.tmpl").write_text("")
    assert dotfiles.main(["update"]) == 1
    assert tools.calls == [["chezmoi", "update", "--apply=false"]]
    assert f"work: update failed ({reason}" in capsys.readouterr().err


def test_init_apply_prepares_all_checkouts_before_applying(
    tools: _FakeTools, repo: Path, config_home: Path
) -> None:
    checkout(repo, "work")
    tools.data_after_init = {"dotfiles_sources": {"work": URL, "private": URL}}
    assert dotfiles.main(["init", "--apply"]) == 0
    assert tools.calls == [
        ["chezmoi", "init"],
        ["git", "clone", "--", URL, str(repo / "managed-private")],
        ["chezmoi", "apply"],
        secondary(repo, config_home, "private", "apply"),
        secondary(repo, config_home, "work", "apply"),
    ]


def test_bootstrap_stops_before_apply_if_clone_fails(tools: _FakeTools) -> None:
    tools.clone_exit = 128
    assert dotfiles.main(["init", "--apply"]) == 1
    assert [call[1] for call in tools.calls] == ["init", "clone"]


def test_bootstrap_does_not_apply_an_unsafe_existing_source(tools: _FakeTools, repo: Path) -> None:
    (checkout(repo, "work") / ".chezmoi.toml.tmpl").touch()
    assert dotfiles.main(["init", "--apply"]) == 1
    assert tools.calls == [["chezmoi", "init"]]


@pytest.mark.parametrize("wsl", [False, True])
@pytest.mark.parametrize(
    "url", ["git@github.com:example/private.git", "ssh://git@github.com/example/private.git"]
)
def test_bootstrap_prepares_github_auth_before_private_clone(
    tools: _FakeTools, repo: Path, monkeypatch: pytest.MonkeyPatch, url: str, *, wsl: bool
) -> None:
    home = repo.parent / "home"
    monkeypatch.setenv("HOME", str(home))
    tools.data = {"wsl": wsl, "dotfiles_sources": {"private": url}}
    assert dotfiles.main(["init", "--apply"]) == 0
    prepare = tools.calls[1]
    assert prepare[:2] == ["chezmoi", "apply"]
    assert "--parent-dirs" in prepare
    assert "--exclude=scripts" in prepare
    assert str(home / ".ssh/github_known_hosts") in prepare
    assert str(home / ".ssh/keys/github-personal.pub") in prepare
    assert (str(home / ".local/libexec/git-ssh-wsl.sh") in prepare) is wsl
    assert (str(home / ".gitconfig") in prepare) is wsl
    assert (str(home / ".ssh/config") in prepare) is not wsl
    assert tools.calls[2][:2] == ["git", "clone"]
