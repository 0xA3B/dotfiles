"""Overlay directory reads against a real chezmoi binary, which renders the templates."""

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest
import tomlkit
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.source import read_overlay_directory

pytestmark = pytest.mark.usefixtures("require_chezmoi")

MODIFY_SCRIPT = "private_dot_app/modify_private_settings.json.tmpl"
OVERLAY_DIRECTORY = "private_dot_app/settings.json.d"


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


@pytest.fixture
def repo(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A dotfiles repository whose config makes `work` active and `old` inactive."""
    root = tmp_path / "repo"
    (root / "managed").mkdir(parents=True)
    config = write(
        tmp_path / "chezmoi.toml",
        '[data]\nflavor = "dark"\n\n[data.dotfiles_sources]\nwork = "git@example.invalid:w"\n'
        'old = ""\n',
    )
    monkeypatch.setenv("CHEZMOI_SOURCE_DIR", str(root / "managed"))
    monkeypatch.setenv("CHEZMOI_CONFIG_FILE", str(config))
    return root


def add_checkout(root: Path, name: str) -> Path:
    checkout = root / f"managed-{name}"
    (checkout / ".git").mkdir(parents=True)
    return checkout


def test_reads_primary_overlays_by_name_then_each_active_secondary_source(repo: Path) -> None:
    primary = repo / "managed" / OVERLAY_DIRECTORY
    write(primary / "20-later.jsonc", '{"b": 2}\n')
    write(primary / "10-first.jsonc.tmpl", '{"flavor": "{{ .flavor }}"}\n')
    write(primary / ".hidden.jsonc", '{"hidden": true}\n')
    work = add_checkout(repo, "work")
    write(work / ".chezmoiroot", "home\n")
    write(work / "home/.chezmoitemplates/team", "sre")
    write(
        work / "home" / OVERLAY_DIRECTORY / "50-work.jsonc.tmpl",
        '{"team": "{{ template "team" }}"}',
    )
    old = add_checkout(repo, "old")
    write(old / OVERLAY_DIRECTORY / "50-old.jsonc", '{"old": true}\n')

    assert read_overlay_directory(MODIFY_SCRIPT).managed == [
        (f"primary:{OVERLAY_DIRECTORY}/10-first.jsonc.tmpl", '{"flavor": "dark"}\n'),
        (f"primary:{OVERLAY_DIRECTORY}/20-later.jsonc", '{"b": 2}\n'),
        (f"work:{OVERLAY_DIRECTORY}/50-work.jsonc.tmpl", '{"team": "sre"}'),
    ]


def test_names_the_overlay_directory_after_a_dot_file_target(repo: Path) -> None:
    write(add_checkout(repo, "work") / "dot_apprc.d/.keep", "")
    write(repo / "managed/dot_apprc.d/10-core.jsonc", "{}\n")

    assert read_overlay_directory("modify_private_dot_apprc").managed == [
        ("primary:dot_apprc.d/10-core.jsonc", "{}\n"),
    ]


def test_reads_only_the_primary_source_when_no_secondary_source_is_configured(
    tmp_path: Path,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CHEZMOI_CONFIG_FILE", str(write(tmp_path / "personal.toml", "[data]\n")))
    write(repo / "managed" / OVERLAY_DIRECTORY / "10-core.jsonc", "{}\n")

    assert read_overlay_directory(MODIFY_SCRIPT).managed == [
        (f"primary:{OVERLAY_DIRECTORY}/10-core.jsonc", "{}\n"),
    ]


def test_reads_active_secondary_sources_alphabetically(
    tmp_path: Path,
    repo: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    config = write(
        tmp_path / "two.toml",
        '[data.dotfiles_sources]\nwork = "git@example.invalid:w"\n'
        'alpha = "git@example.invalid:a"\n',
    )
    monkeypatch.setenv("CHEZMOI_CONFIG_FILE", str(config))
    for name in ("work", "alpha"):
        write(add_checkout(repo, name) / OVERLAY_DIRECTORY / f"50-{name}.jsonc", "{}\n")

    assert [label for label, _ in read_overlay_directory(MODIFY_SCRIPT).managed] == [
        f"alpha:{OVERLAY_DIRECTORY}/50-alpha.jsonc",
        f"work:{OVERLAY_DIRECTORY}/50-work.jsonc",
    ]


@pytest.mark.parametrize("directory_exists", [False, True], ids=["absent", "not-a-git-checkout"])
def test_fails_when_an_active_secondary_source_has_no_checkout(
    repo: Path, *, directory_exists: bool
) -> None:
    write(repo / "managed" / OVERLAY_DIRECTORY / "10-core.jsonc", "{}\n")
    if directory_exists:
        write(repo / "managed-work" / OVERLAY_DIRECTORY / "50-work.jsonc", "{}\n")

    with pytest.raises(ChezmoiModifyError, match="active source work has no checkout"):
        read_overlay_directory(MODIFY_SCRIPT)


@pytest.mark.parametrize("kind", ["missing", "file", "dangling-symlink"])
def test_rejects_an_invalid_secondary_source_root(repo: Path, kind: str) -> None:
    work = add_checkout(repo, "work")
    write(work / ".chezmoiroot", "home\n")
    if kind == "file":
        write(work / "home", "not a directory")
    elif kind == "dangling-symlink":
        (work / "home").symlink_to(work / "missing")

    with pytest.raises(ChezmoiModifyError, match=r"active source work.*source root"):
        read_overlay_directory(MODIFY_SCRIPT)


def test_a_secondary_checkout_without_the_overlay_directory_supplies_nothing(repo: Path) -> None:
    write(repo / "managed" / OVERLAY_DIRECTORY / "10-core.jsonc", "{}\n")
    work = add_checkout(repo, "work")
    write(work / ".chezmoiroot", "home\n")
    (work / "home").mkdir()

    assert read_overlay_directory(MODIFY_SCRIPT).managed == [
        (f"primary:{OVERLAY_DIRECTORY}/10-core.jsonc", "{}\n"),
    ]


def test_accepts_an_overlay_directory_that_holds_only_hidden_files(repo: Path) -> None:
    write(repo / "managed" / OVERLAY_DIRECTORY / "10-core.jsonc", "{}\n")
    write(add_checkout(repo, "work") / OVERLAY_DIRECTORY / ".keep", "")

    assert read_overlay_directory(MODIFY_SCRIPT).managed == [
        (f"primary:{OVERLAY_DIRECTORY}/10-core.jsonc", "{}\n"),
    ]


def test_fails_when_an_overlay_cannot_be_rendered(repo: Path) -> None:
    work = add_checkout(repo, "work")
    write(work / OVERLAY_DIRECTORY / "50-work.jsonc.tmpl", "{{ .missing.key }}\n")

    with pytest.raises(ChezmoiModifyError, match=re.escape(f"work:{OVERLAY_DIRECTORY}/50-work")):
        read_overlay_directory(MODIFY_SCRIPT)


def test_fails_when_an_overlay_directory_cannot_be_listed(repo: Path) -> None:
    work = add_checkout(repo, "work")
    write(work / OVERLAY_DIRECTORY / "50-work.jsonc", "{}\n")
    (work / "private_dot_app").chmod(0)
    try:
        with pytest.raises(ChezmoiModifyError, match=re.escape(f"work:{OVERLAY_DIRECTORY}")):
            read_overlay_directory(MODIFY_SCRIPT)
    finally:
        (work / "private_dot_app").chmod(0o755)


def test_rejects_an_overlay_that_links_outside_its_source(tmp_path: Path, repo: Path) -> None:
    add_checkout(repo, "work")
    outside = write(tmp_path / "private.jsonc", '{"private": true}\n')
    overlay = repo / "managed" / OVERLAY_DIRECTORY / "10-core.jsonc"
    overlay.parent.mkdir(parents=True)
    overlay.symlink_to(outside)

    with pytest.raises(ChezmoiModifyError, match="outside its source"):
        read_overlay_directory(MODIFY_SCRIPT)


@pytest.mark.usefixtures("repo")
@pytest.mark.parametrize("modify_script", ["/abs/modify_settings.json", "../modify_settings.json"])
def test_rejects_a_modify_script_path_outside_the_primary_source(modify_script: str) -> None:
    with pytest.raises(ChezmoiModifyError, match=r"relative|outside CHEZMOI_SOURCE_DIR"):
        read_overlay_directory(modify_script)


_REPO = Path(__file__).resolve().parent.parent
_MODIFY_BODIES = ("modify_claude_settings.py", "modify_antigravity_settings.py")


def run_chezmoi(
    tmp_path: Path,
    repo: Path,
    target: Path,
    modify_body: str = "modify_claude_settings.py",
    *,
    apply: bool = False,
) -> subprocess.CompletedProcess[str]:
    """Render with chezmoi cat, or write the target with chezmoi apply when requested."""
    (repo / "tools").symlink_to(_REPO / "tools")
    templates = repo / "managed/.chezmoitemplates"
    templates.mkdir(parents=True, exist_ok=True)
    shutil.copy(_REPO / "managed/.chezmoitemplates" / modify_body, templates)
    return subprocess.run(  # noqa: S603
        [  # noqa: S607
            "chezmoi",
            "--source",
            str(repo / "managed"),
            "--destination",
            str(tmp_path / "home"),
            "--config",
            os.environ["CHEZMOI_CONFIG_FILE"],
            "--persistent-state",
            str(tmp_path / "state.boltdb"),
            *(["apply", "--force"] if apply else ["cat"]),
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
    )


@pytest.mark.parametrize("modify_body", _MODIFY_BODIES, ids=["claude", "antigravity"])
def test_modify_script_applies_the_composed_overlays_to_the_live_file(
    tmp_path: Path,
    repo: Path,
    modify_body: str,
) -> None:
    write(repo / "managed" / MODIFY_SCRIPT, f'{{{{- template "{modify_body}" . -}}}}\n')
    write(
        repo / "managed" / OVERLAY_DIRECTORY / "10-core.jsonc",
        '{\n  // Core.\n  "theme": "dark",\n  "deny": ["Bash(sudo *)"],\n}\n',
    )
    work = add_checkout(repo, "work")
    write(work / OVERLAY_DIRECTORY / "50-work.jsonc", '{"deny": ["Bash(tool *)"]}\n')
    target = write(tmp_path / "home/.app/settings.json", '{"local": "→ kept", "theme": "light"}\n')

    result = run_chezmoi(tmp_path, repo, target, modify_body)

    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "local": "→ kept",
        "theme": "dark",
        "deny": ["Bash(sudo *)", "Bash(tool *)"],
    }
    assert "→ kept" in result.stdout


@pytest.mark.parametrize("modify_body", _MODIFY_BODIES, ids=["claude", "antigravity"])
def test_modify_script_keeps_the_live_text_when_only_array_order_differs(
    tmp_path: Path,
    repo: Path,
    modify_body: str,
) -> None:
    write(repo / "managed" / MODIFY_SCRIPT, f'{{{{- template "{modify_body}" . -}}}}\n')
    write(
        repo / "managed" / OVERLAY_DIRECTORY / "10-core.jsonc", '{"p": {"deny": ["Bash(sudo *)"]}}'
    )
    work = add_checkout(repo, "work")
    write(work / OVERLAY_DIRECTORY / "50-work.jsonc", '{"p": {"deny": ["Bash(tool *)"]}}\n')
    live = '{\n  "p": {"deny": ["Bash(tool *)", "Bash(sudo *)"]}\n}\n'
    target = write(tmp_path / "home/.app/settings.json", live)

    result = run_chezmoi(tmp_path, repo, target, modify_body)

    assert result.returncode == 0, result.stderr
    assert result.stdout == live


@pytest.mark.parametrize("modify_body", _MODIFY_BODIES, ids=["claude", "antigravity"])
def test_modify_script_fails_without_writing_when_an_overlay_is_missing(
    tmp_path: Path,
    repo: Path,
    modify_body: str,
) -> None:
    write(repo / "managed" / MODIFY_SCRIPT, f'{{{{- template "{modify_body}" . -}}}}\n')
    target = write(tmp_path / "home/.app/settings.json", '{"deny": ["Bash(tool *)"]}\n')

    before = target.read_bytes()
    result = run_chezmoi(tmp_path, repo, target, modify_body, apply=True)

    assert result.returncode != 0
    assert target.read_bytes() == before
    assert "active source work has no checkout" in result.stderr


def test_uv_modify_script_composes_its_overlay_directory_into_the_live_config(
    tmp_path: Path,
    repo: Path,
) -> None:
    script = repo / "managed/dot_config/uv/modify_uv.toml"
    script.parent.mkdir(parents=True)
    shutil.copy(_REPO / "managed/dot_config/uv/modify_uv.toml", script)
    write(
        repo / "managed/dot_config/uv/uv.toml.d/10-core.toml",
        'exclude-newer = "3 days"\n\n[[index]]\nname = "pypi"\nurl = "https://pypi.example/simple"\n',
    )
    work = add_checkout(repo, "work")
    write(
        work / "dot_config/uv/uv.toml.d/90-work.remove.toml.tmpl",
        'old = "{{ .flavor }}"\nmissing = true\nexclude-newer = "3 days"\n',
    )
    write(
        work / "dot_config/uv/uv.toml.d/50-work.toml",
        '[[index]]\nname = "internal"\nurl = "https://packages.example/simple"\nexplicit = true\n',
    )
    target = write(
        tmp_path / "home/.config/uv/uv.toml",
        'cache-dir = "/kept"\nold = "dark"\n',
    )

    result = run_chezmoi(tmp_path, repo, target)

    assert result.returncode == 0, result.stderr
    assert tomlkit.parse(result.stdout).unwrap() == {
        "cache-dir": "/kept",
        "exclude-newer": "3 days",
        "index": [
            {"name": "pypi", "url": "https://pypi.example/simple"},
            {"name": "internal", "url": "https://packages.example/simple", "explicit": True},
        ],
    }


@pytest.mark.parametrize(
    ("kind", "reason"),
    [
        ("absolute", "unsafe source root"),
        ("parent", "unsafe source root"),
        ("symlink", "source root outside its checkout"),
        ("linked-marker", "unsafe .chezmoiroot"),
        ("outside-directory", "resolves outside its source"),
        ("dangling-directory", "is unavailable"),
        ("dangling-parent", "is unavailable"),
    ],
)
def test_rejects_unsafe_overlay_locations(repo: Path, kind: str, reason: str) -> None:
    work = add_checkout(repo, "work")
    outside = repo / "outside"
    outside.mkdir()
    if kind == "linked-marker":
        (work / ".chezmoiroot").symlink_to(write(outside / "root", "."))
    elif kind == "outside-directory":
        (work / "private_dot_app").mkdir()
        (work / OVERLAY_DIRECTORY).symlink_to(outside)
    elif kind == "dangling-parent":
        (work / "private_dot_app").symlink_to(work / "missing")
    elif kind == "dangling-directory":
        (work / "private_dot_app").mkdir()
        (work / OVERLAY_DIRECTORY).symlink_to(work / "missing")
    elif kind == "symlink":
        (work / "home").symlink_to(outside)
        write(work / ".chezmoiroot", "home")
    else:
        write(work / ".chezmoiroot", str(outside) if kind == "absolute" else "../outside")
    with pytest.raises(ChezmoiModifyError, match=re.escape(reason)):
        read_overlay_directory(MODIFY_SCRIPT)


def test_directory_separates_removals_from_managed_settings(repo: Path) -> None:
    write(repo / "managed" / OVERLAY_DIRECTORY / "10.json", '{"keep":true}')
    work = add_checkout(repo, "work")
    write(work / OVERLAY_DIRECTORY / "10.remove.json", '{"old":1}')
    write(work / OVERLAY_DIRECTORY / "20.remove.jsonc.tmpl", '{"theme":"{{ .flavor }}"}')
    overlays = read_overlay_directory(MODIFY_SCRIPT)
    assert overlays.managed == [(f"primary:{OVERLAY_DIRECTORY}/10.json", '{"keep":true}')]
    assert overlays.removals == [
        (f"work:{OVERLAY_DIRECTORY}/10.remove.json", '{"old":1}'),
        (f"work:{OVERLAY_DIRECTORY}/20.remove.jsonc.tmpl", '{"theme":"dark"}'),
    ]


def test_modify_script_retires_settings_without_adding_absent_ones(
    tmp_path: Path, repo: Path
) -> None:
    write(repo / "managed" / MODIFY_SCRIPT, '{{- template "modify_claude_settings.py" . -}}')
    write(repo / "managed" / OVERLAY_DIRECTORY / "10.json", '{"keep":true}')
    work = add_checkout(repo, "work")
    write(work / OVERLAY_DIRECTORY / "00.remove.jsonc", '{"old":true,"missing":1,"keep":true}')
    target = write(tmp_path / "home/.app/settings.json", '{"old":true}')
    result = run_chezmoi(tmp_path, repo, target)
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {"keep": True}


@pytest.mark.parametrize("filename", ["bad.remove.toml", "bad.remove.yaml", "bad.remove.json.bak"])
def test_json_directory_rejects_misnamed_removals(repo: Path, filename: str) -> None:
    write(add_checkout(repo, "work") / OVERLAY_DIRECTORY / filename, "{}")
    with pytest.raises(ChezmoiModifyError, match=re.escape(filename)):
        read_overlay_directory(MODIFY_SCRIPT)


def test_undecodable_removal_names_the_source(repo: Path) -> None:
    work = add_checkout(repo, "work")
    path = write(work / OVERLAY_DIRECTORY / "old.remove.json", "")
    path.write_bytes(b"\xff")
    with pytest.raises(
        ChezmoiModifyError, match=re.escape(f"work:{OVERLAY_DIRECTORY}/{path.name}")
    ):
        read_overlay_directory(MODIFY_SCRIPT)


def test_reserved_name_cannot_supply_secondary_overlays(repo: Path) -> None:
    write(
        repo.parent / "chezmoi.toml", '[data.dotfiles_sources]\nprimary = "git@example.invalid:x"\n'
    )
    add_checkout(repo, "primary")
    with pytest.raises(ChezmoiModifyError, match="invalid secondary source name"):
        read_overlay_directory(MODIFY_SCRIPT)
