from pathlib import Path

import pytest
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.source import read_single_overlay, read_source_template_text, read_source_text


def test_read_source_text_resolves_relative_paths_from_chezmoi_source_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    managed_file = source_dir / "dot_config" / "uv" / "uv.managed.toml"
    managed_file.parent.mkdir(parents=True)
    managed_file.write_text('exclude-newer = "3 days"\n', encoding="utf-8")
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(source_dir))

    assert read_source_text("dot_config/uv/uv.managed.toml") == 'exclude-newer = "3 days"\n'


def test_read_source_text_rejects_absolute_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(tmp_path))

    with pytest.raises(ChezmoiModifyError, match="must be relative"):
        read_source_text(str(tmp_path / "managed.toml"))


def test_read_source_text_rejects_paths_outside_source_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(source_dir))

    with pytest.raises(ChezmoiModifyError, match="outside CHEZMOI_SOURCE_DIR"):
        read_source_text("../private.txt")


def test_read_source_text_rejects_symlinks_outside_source_dir(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    private_file = tmp_path / "private.txt"
    private_file.write_text("private\n", encoding="utf-8")
    (source_dir / "linked.txt").symlink_to(private_file)
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(source_dir))

    with pytest.raises(ChezmoiModifyError, match="outside CHEZMOI_SOURCE_DIR"):
        read_source_text("linked.txt")


def test_read_source_text_requires_chezmoi_source_dir(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("CHEZMOI_SOURCE_DIR", raising=False)

    with pytest.raises(ChezmoiModifyError, match="CHEZMOI_SOURCE_DIR is not set"):
        read_source_text("dot_npmrc.managed")


def test_read_source_text_raises_for_missing_file(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(tmp_path))

    with pytest.raises(ChezmoiModifyError, match="source file does not exist"):
        read_source_text("missing.managed")


def write_fake_chezmoi(path: Path, body: str) -> Path:
    """Write a chezmoi stand-in that records its arguments, one per line, then runs `body`."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'#!/bin/sh\nprintf \'%s\\n\' "$@" >"$CHEZMOI_ARGS_LOG"\n{body}')
    path.chmod(0o755)
    return path


def write_template(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """Write a template below a CHEZMOI_SOURCE_DIR and log fake chezmoi arguments beside it."""
    template = tmp_path / "source" / "settings.managed.jsonc.tmpl"
    template.parent.mkdir()
    template.write_text('{"home": "{{ .chezmoi.homeDir }}"}\n', encoding="utf-8")
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(template.parent))
    monkeypatch.setenv("CHEZMOI_ARGS_LOG", str(tmp_path / "args.log"))
    return template


RENDERED = "printf '%s\\n' '{\"home\": \"/Users/example\"}'\n"


def test_read_source_template_text_renders_with_chezmoi_on_path(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    template = write_template(monkeypatch, tmp_path)
    write_fake_chezmoi(tmp_path / "bin" / "chezmoi", RENDERED)
    monkeypatch.setenv("PATH", str(tmp_path / "bin"))
    monkeypatch.delenv("CHEZMOI_EXECUTABLE", raising=False)
    monkeypatch.delenv("CHEZMOI_CONFIG_FILE", raising=False)

    assert read_source_template_text("settings.managed.jsonc.tmpl") == (
        '{"home": "/Users/example"}\n'
    )
    assert (tmp_path / "args.log").read_text(encoding="utf-8").splitlines() == [
        "execute-template",
        "--source",
        str(template.parent),
        "--file",
        str(template),
    ]


def test_read_source_template_text_uses_the_running_chezmoi_and_its_config(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    template = write_template(monkeypatch, tmp_path)
    # A chezmoi run exports its own binary and config to the modify scripts it starts.
    chezmoi = write_fake_chezmoi(tmp_path / "opt" / "chezmoi", RENDERED)
    monkeypatch.setenv("CHEZMOI_EXECUTABLE", str(chezmoi))
    monkeypatch.setenv("CHEZMOI_CONFIG_FILE", "/home/example/chezmoi.toml")

    assert read_source_template_text("settings.managed.jsonc.tmpl") == (
        '{"home": "/Users/example"}\n'
    )
    assert (tmp_path / "args.log").read_text(encoding="utf-8").splitlines() == [
        "--config",
        "/home/example/chezmoi.toml",
        "execute-template",
        "--source",
        str(template.parent),
        "--file",
        str(template),
    ]


def test_read_source_template_text_reports_render_errors(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    source_dir = tmp_path / "source"
    source_dir.mkdir()
    (source_dir / "settings.managed.jsonc.tmpl").write_text("{{ bad template }}\n")
    chezmoi = write_fake_chezmoi(tmp_path / "chezmoi", "echo 'template failed' >&2\nexit 1\n")
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(source_dir))
    monkeypatch.setenv("CHEZMOI_EXECUTABLE", str(chezmoi))
    monkeypatch.setenv("CHEZMOI_ARGS_LOG", str(tmp_path / "args.log"))

    with pytest.raises(
        ChezmoiModifyError, match="source template could not be rendered: template failed"
    ):
        read_source_template_text("settings.managed.jsonc.tmpl")


@pytest.mark.parametrize(
    "filename", ["app.managed.json", "app.remove.json", "app.remove.json.tmpl"]
)
def test_single_overlay_rejects_escaping_inputs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, filename: str
) -> None:
    source = tmp_path / "managed"
    source.mkdir()
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(source))
    outside = tmp_path / "outside"
    outside.write_text("{}")
    if filename != "app.managed.json":
        (source / "app.managed.json").write_text("{}")
    (source / filename).symlink_to(outside)
    with pytest.raises(ChezmoiModifyError, match="outside"):
        read_single_overlay("modify_app.json", "app.managed.json")


def test_single_overlay_requires_managed_input(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(tmp_path))
    (tmp_path / "app.remove.json").write_text("{}")
    with pytest.raises(ChezmoiModifyError, match=r"app\.managed\.json"):
        read_single_overlay("modify_app.json", "app.managed.json")


def test_single_overlay_requires_a_managed_marker() -> None:
    with pytest.raises(ChezmoiModifyError, match=r"expected a \.managed filename"):
        read_single_overlay("modify_app.json", "app.json")


def test_single_overlay_reports_undecodable_sibling(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(tmp_path))
    (tmp_path / "app.managed.json").write_text("{}")
    (tmp_path / "app.remove.json").write_bytes(b"\xff")
    with pytest.raises(ChezmoiModifyError, match=r"app\.remove\.json: cannot read"):
        read_single_overlay("modify_app.json", "app.managed.json")
