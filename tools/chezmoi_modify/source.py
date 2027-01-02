"""Safe source-repository file reads for modify scripts."""

import os
import re
from dataclasses import dataclass, field
from pathlib import Path
lazy import json
lazy import subprocess

from chezmoi_modify.exceptions import ChezmoiModifyError


def read_source_text(relative_path: str) -> str:
    """Read a UTF-8 file below CHEZMOI_SOURCE_DIR."""
    try:
        return _source_path(relative_path).read_text(encoding="utf-8")
    except (OSError, UnicodeError) as error:
        raise ChezmoiModifyError(f"cannot read {relative_path}: {error}") from error


def read_source_template_text(relative_path: str) -> str:
    """Render a chezmoi template file below CHEZMOI_SOURCE_DIR."""
    source_dir = _source_dir()
    source_path = _source_path(relative_path)
    try:
        return _chezmoi("execute-template", "--source", str(source_dir), "--file", str(source_path))
    except ChezmoiModifyError as error:
        msg = f"source template could not be rendered: {error}"
        raise ChezmoiModifyError(msg) from error


@dataclass
class Overlays:
    """Ordered Managed overlays and independent Removal overlays, labeled for errors.

    In an Overlay directory the .remove marker precedes the format suffix.
    """

    managed: list[tuple[str, str]] = field(default_factory=list)
    removals: list[tuple[str, str]] = field(default_factory=list)


def _read_sibling(path: Path) -> str:
    reader = read_source_template_text if path.suffix == ".tmpl" else read_source_text
    try:
        return reader(str(path))
    except ChezmoiModifyError as error:
        raise ChezmoiModifyError(f"{path}: {error}") from error


def read_single_overlay(modify_script: str, filename: str) -> tuple[str, list[tuple[str, str]]]:
    """Read a required Managed overlay and optional plain or templated removal siblings.

    Single overlays belong to the current source only. Replace the filename's
    ``.managed`` marker with ``.remove``, retaining any format suffix. Return
    managed text and a separate list of labeled removal texts.
    """
    path = Path(modify_script).with_name(filename)
    base = filename.removesuffix(".tmpl")
    retired = base.replace(".managed", ".remove", 1)
    if retired == base:
        raise ChezmoiModifyError(f"expected a .managed filename: {filename}")
    root = _source_dir()
    managed = _read_sibling(path)
    removals = []
    for name in (retired, retired + ".tmpl"):
        relative = path.with_name(name)
        candidate = root / relative
        try:
            candidate.lstat()
        except FileNotFoundError:
            continue
        except OSError as error:
            raise ChezmoiModifyError(f"cannot inspect {relative}: {error}") from error
        removals.append((str(relative), _read_sibling(relative)))
    return managed, removals


def read_overlay_directory(modify_script: str) -> Overlays:
    """Read the overlay directory of a modify script from every source, in apply order.

    ``modify_script`` is the script's path below CHEZMOI_SOURCE_DIR, as chezmoi passes it
    in CHEZMOI_SOURCE_FILE. Its overlay directory sits beside it and is named after its
    target with a ``.d`` suffix: ``modify_private_settings.json`` reads
    ``settings.json.d/``. The primary source comes first, then the same path in each
    active secondary source, alphabetically by name; within a source, overlays sort by
    file name, and hidden files are skipped. A ``.tmpl`` overlay renders with its own
    source as the template source. Separates Removal overlays by suffix. Each label names
    the source and the overlay's path.

    A valid source without the overlay directory supplies no overlays. Raises ChezmoiModifyError
    if an active secondary source lacks a checkout or source root, or if an overlay directory
    or overlay cannot be read or rendered. Skipping an unreadable source would drop its settings.
    """
    primary = _source_dir()
    script_path = _source_path(modify_script, must_exist=False)
    overlay_directory = str(Path(modify_script).parent / _overlay_directory_name(script_path.name))

    suffix = Path(overlay_directory.removesuffix(".d")).suffix
    removal_suffixes = (
        (".remove.json", ".remove.jsonc")
        if suffix in {".json", ".jsonc"}
        else (f".remove{suffix}",)
    )
    sources = [("primary", primary), *_active_secondary_sources(primary)]
    overlays = Overlays()
    for name, root in sources:
        directory = root / overlay_directory
        try:
            # A missing directory is optional. A dangling link is an unreadable input.
            if not directory.resolve().is_relative_to(root):
                raise ChezmoiModifyError(
                    f"overlay directory {name}:{overlay_directory} resolves outside its source"
                )
            paths = sorted(directory.iterdir())
        except FileNotFoundError:
            if not root.is_dir() or any(
                part.is_symlink() and not part.exists()
                for part in (directory, *directory.parents)
                if part.is_relative_to(root)
            ):
                raise ChezmoiModifyError(
                    f"overlay directory {name}:{overlay_directory} is unavailable"
                ) from None
            continue
        except OSError as error:
            msg = f"overlay directory {name}:{overlay_directory} could not be listed: {error}"
            raise ChezmoiModifyError(msg) from error
        for path in paths:
            if path.name.startswith("."):
                continue
            label = f"{name}:{overlay_directory}/{path.name}"
            filename = path.name.removesuffix(".tmpl")
            removal = filename.endswith(removal_suffixes)
            if not removal and (".remove." in filename or filename.endswith(".remove")):
                raise ChezmoiModifyError(f"unsupported Removal overlay: {label}")
            entries = overlays.removals if removal else overlays.managed
            entries.append((label, _read_overlay(root, path, label)))
    return overlays


def _source_path(relative_path: str, *, must_exist: bool = True) -> Path:
    source_dir = _source_dir()
    requested_path = Path(relative_path)
    if requested_path.is_absolute():
        msg = f"source path must be relative: {relative_path}"
        raise ChezmoiModifyError(msg)

    source_path = (source_dir / requested_path).resolve()
    if not source_path.is_relative_to(source_dir):
        msg = f"source path resolves outside CHEZMOI_SOURCE_DIR: {relative_path}"
        raise ChezmoiModifyError(msg)
    if must_exist and not source_path.exists():
        msg = f"source file does not exist: {relative_path}"
        raise ChezmoiModifyError(msg)

    return source_path


def _source_dir() -> Path:
    chezmoi_source_dir = os.environ.get("CHEZMOI_SOURCE_DIR", "")
    if not chezmoi_source_dir:
        msg = "CHEZMOI_SOURCE_DIR is not set"
        raise ChezmoiModifyError(msg)
    return Path(chezmoi_source_dir).resolve()


# chezmoi source attribute prefixes that can precede a modify script's target name.
_ATTRIBUTE_PREFIXES = ("modify_", "encrypted_", "private_", "readonly_", "executable_")


def _overlay_directory_name(script_name: str) -> str:
    name = script_name.removesuffix(".tmpl")
    for prefix in _ATTRIBUTE_PREFIXES:
        name = name.removeprefix(prefix)
    return f"{name}.d"


def _active_secondary_sources(primary: Path) -> list[tuple[str, Path]]:
    """List active secondary sources the way the dotfiles wrapper does: a non-empty URL."""
    registry = json.loads(
        _chezmoi(
            "execute-template", "--source", str(primary), '{{ get . "dotfiles_sources" | toJson }}'
        )
    )
    sources: list[tuple[str, Path]] = []
    for name in sorted(registry or {}):
        if not registry[name]:
            continue
        if name == "primary" or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", name):
            raise ChezmoiModifyError("invalid secondary source name")
        checkout = primary.parent / f"managed-{name}"
        if checkout.is_symlink():
            raise ChezmoiModifyError(f"active source {name} must be a nested checkout")
        if not (checkout / ".git").exists():
            msg = f"active source {name} has no checkout at {checkout}; run dotfiles init"
            raise ChezmoiModifyError(msg)
        root_file = checkout / ".chezmoiroot"
        try:
            root = checkout
            if root_file.exists(follow_symlinks=False):
                if not root_file.resolve().is_relative_to(checkout):
                    raise ChezmoiModifyError(f"active source {name} has an unsafe .chezmoiroot")
                relative = Path(root_file.read_text(encoding="utf-8").strip())
                if relative.is_absolute() or ".." in relative.parts:
                    raise ChezmoiModifyError(f"active source {name} has an unsafe source root")
                root = checkout / relative
            root = root.resolve()
        except (OSError, ValueError) as error:
            msg = f"active source {name} could not resolve its source root: {error}"
            raise ChezmoiModifyError(msg) from error
        if not root.is_relative_to(checkout):
            raise ChezmoiModifyError(f"active source {name} has a source root outside its checkout")
        if not root.is_dir():
            msg = f"active source {name} has no source root directory at {root}"
            raise ChezmoiModifyError(msg)
        sources.append((name, root))
    return sources


def _read_overlay(root: Path, path: Path, label: str) -> str:
    if not path.resolve().is_relative_to(root):
        msg = f"overlay {label} resolves outside its source"
        raise ChezmoiModifyError(msg)
    try:
        if path.suffix == ".tmpl":
            return _chezmoi("execute-template", "--source", str(root), "--file", str(path))
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeError, ChezmoiModifyError) as error:
        msg = f"overlay {label} could not be read: {error}"
        raise ChezmoiModifyError(msg) from error


def _chezmoi(*args: str) -> str:
    """Run chezmoi with the binary and config of the chezmoi run that started this script."""
    executable = os.environ.get("CHEZMOI_EXECUTABLE") or "chezmoi"
    config_file = os.environ.get("CHEZMOI_CONFIG_FILE", "")
    config_args = ["--config", config_file] if config_file else []
    try:
        result = subprocess.run(  # noqa: S603
            [executable, *config_args, *args],
            check=True,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError as error:
        msg = "chezmoi command is not available"
        raise ChezmoiModifyError(msg) from error
    except subprocess.CalledProcessError as error:
        raise ChezmoiModifyError(error.stderr.strip()) from error
    return result.stdout
