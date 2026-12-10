import json
from pathlib import Path

import pytest
from support import load_script

gc = load_script("generate-completions")


@pytest.fixture
def config_home(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    (tmp_path / "generate-completions").mkdir()
    return tmp_path


def write_config(config_home: Path, filename: str, commands: object) -> Path:
    path = config_home / "generate-completions" / filename
    path.write_text(json.dumps({"commands": commands}))
    return path


def test_load_commands_merges_local_over_base(config_home: Path) -> None:
    write_config(
        config_home,
        "config.json",
        {
            "chezmoi": {"generator": ["chezmoi", "completion", "{shell}"]},
            "dropped": {"generator": ["dropped"]},
            "kept": {"generator": ["kept"]},
        },
    )
    write_config(
        config_home,
        "config.local.json",
        {
            "chezmoi": {"generator": ["work-chezmoi", "completion", "{shell}"]},
            "dropped": None,
            "work-tool": {"generator": ["work-tool", "completions", "{shell}"]},
        },
    )

    commands = gc.load_commands()

    assert sorted(commands) == ["chezmoi", "kept", "work-tool"]
    assert commands["chezmoi"]["generator"][0] == "work-chezmoi"


def write_drop_in(config_home: Path, filename: str, commands: object) -> Path:
    drop_ins = config_home / "generate-completions" / "config.d"
    drop_ins.mkdir(exist_ok=True)
    path = drop_ins / filename
    path.write_text(json.dumps({"commands": commands}))
    return path


def test_load_commands_merges_drop_ins_between_base_and_local(config_home: Path) -> None:
    write_config(
        config_home,
        "config.json",
        {"base": {"generator": ["base"]}, "shared": {"generator": ["from-base"]}},
    )
    write_drop_in(
        config_home,
        "work.json",
        {
            "base": None,
            "shared": {"generator": ["from-drop-in"]},
            "work-tool": {"generator": ["work-tool"]},
        },
    )
    write_config(config_home, "config.local.json", {"work-tool": {"generator": ["from-local"]}})

    commands = gc.load_commands()

    assert sorted(commands) == ["shared", "work-tool"]
    assert commands["shared"]["generator"] == ["from-drop-in"]
    assert commands["work-tool"]["generator"] == ["from-local"]


def test_load_commands_applies_drop_ins_in_name_order(config_home: Path) -> None:
    write_config(config_home, "config.json", {})
    write_drop_in(config_home, "20-later.json", {"tool": {"generator": ["later"]}})
    write_drop_in(config_home, "10-earlier.json", {"tool": {"generator": ["earlier"]}})

    assert gc.load_commands()["tool"]["generator"] == ["later"]


def test_load_commands_ignores_drop_ins_without_json_suffix(config_home: Path) -> None:
    write_config(config_home, "config.json", {})
    write_drop_in(config_home, "work.json.bak", {"stale": {"generator": ["stale"]}})

    assert gc.load_commands() == {}


def test_load_commands_accepts_a_drop_in_without_base_config(config_home: Path) -> None:
    write_drop_in(config_home, "work.json", {"tool": {"generator": ["tool"]}})

    assert sorted(gc.load_commands()) == ["tool"]


def test_load_commands_names_a_malformed_drop_in(config_home: Path) -> None:
    write_config(config_home, "config.json", {})
    drop_in = write_drop_in(config_home, "work.json", {})
    drop_in.write_text("{not json")

    with pytest.raises(gc.ConfigError, match=r"config\.d/work\.json"):
        gc.load_commands()


@pytest.mark.usefixtures("config_home")
def test_load_commands_without_any_config_fails() -> None:
    with pytest.raises(gc.ConfigError, match="no config found"):
        gc.load_commands()


def test_load_commands_rejects_malformed_config(config_home: Path) -> None:
    path = config_home / "generate-completions" / "config.json"
    path.write_text(json.dumps({"commands": ["not", "a", "mapping"]}))

    with pytest.raises(gc.ConfigError, match="commands"):
        gc.load_commands()


def test_default_targets_follow_shell_conventions(config_home: Path) -> None:
    entry = {"generator": ["tool"]}

    fish = gc.resolve_target("tool", entry, "fish")
    zsh = gc.resolve_target("tool", entry, "zsh")

    assert fish == config_home / "fish" / "completions" / "tool.fish"
    assert zsh == config_home / "zsh" / "completions" / "_tool"


def test_target_override_expands_tilde(config_home: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(config_home))
    entry = {"generator": ["tool"], "targets": {"fish": "~/custom/tool.fish"}}

    assert gc.resolve_target("tool", entry, "fish") == config_home / "custom" / "tool.fish"


def test_generator_substitutes_shell_placeholder() -> None:
    entry = {"generator": ["tool", "--completions={shell}"]}

    assert gc.command_generator("tool", entry, "fish") == ["tool", "--completions=fish"]


def test_generate_shell_writes_target(config_home: Path) -> None:
    entry = {"generator": ["sh", "-c", "echo {shell}"]}

    assert gc.generate_shell("tool", entry, "fish") is True
    target = config_home / "fish" / "completions" / "tool.fish"
    assert target.read_text() == "fish\n"


@pytest.mark.usefixtures("config_home")
def test_generate_shell_missing_binary_skips(capsys: pytest.CaptureFixture[str]) -> None:
    entry = {"generator": ["definitely-not-on-path-12345"]}

    assert gc.generate_shell("tool", entry, "fish") is False
    assert "not found in PATH" in capsys.readouterr().err


def test_generate_shell_discards_empty_output(config_home: Path) -> None:
    entry = {"generator": ["sh", "-c", "true"]}

    assert gc.generate_shell("tool", entry, "fish") is False
    completions_dir = config_home / "fish" / "completions"
    assert list(completions_dir.iterdir()) == []


def test_generate_shell_discards_failed_generator(config_home: Path) -> None:
    entry = {"generator": ["sh", "-c", "echo partial; exit 1"]}

    assert gc.generate_shell("tool", entry, "fish") is False
    completions_dir = config_home / "fish" / "completions"
    assert list(completions_dir.iterdir()) == []


def test_main_generates_for_all_shells(config_home: Path) -> None:
    write_config(
        config_home,
        "config.json",
        {"tool": {"generator": ["sh", "-c", "echo {shell}"]}},
    )

    assert gc.main([]) == 0
    assert (config_home / "fish" / "completions" / "tool.fish").read_text() == "fish\n"
    assert (config_home / "zsh" / "completions" / "_tool").read_text() == "zsh\n"


def test_main_rejects_unsupported_command(
    config_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config(config_home, "config.json", {"tool": {"generator": ["tool"]}})

    assert gc.main(["nope"]) == 1
    assert "Unsupported command 'nope'" in capsys.readouterr().err


def test_main_reports_config_errors_for_bad_entries(
    config_home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    write_config(config_home, "config.json", {"tool": {"generator": "not-a-list"}})

    assert gc.main(["tool"]) == 1
    assert "generator" in capsys.readouterr().err
