#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.15,<3.16"
# ///

import os
import sys
from pathlib import Path


def add_helper_path() -> None:
    """Add the repo helper library to sys.path."""
    chezmoi_source_dir = os.environ.get("CHEZMOI_SOURCE_DIR")
    if chezmoi_source_dir is None:
        sys.exit("modify_private_settings.json: CHEZMOI_SOURCE_DIR is not set")
    sys.path.insert(0, str(Path(chezmoi_source_dir).parent / "tools"))


add_helper_path()

from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.jsonc import merge_jsonc_overlay
from chezmoi_modify.source import read_source_template_text

MANAGED_CONFIG_FILENAME = "settings.managed.jsonc.tmpl"


def managed_config_source_path() -> str:
    """Resolve the overlay sitting beside this modify script in the source tree.

    Deriving the path from CHEZMOI_SOURCE_FILE keeps the lookup correct even when
    the source directories carry chezmoi attribute prefixes such as ``private_``.
    """
    source_file = os.environ.get("CHEZMOI_SOURCE_FILE", "")
    if not source_file:
        sys.exit("modify_private_settings.json: CHEZMOI_SOURCE_FILE is not set")
    return str(Path(source_file).parent / MANAGED_CONFIG_FILENAME)


def main() -> None:
    """Merge managed editor settings into the live user settings."""
    managed = read_source_template_text(managed_config_source_path())
    result = merge_jsonc_overlay(sys.stdin.read(), managed)
    for diagnostic in result.diagnostics:
        print(f"{diagnostic.severity}: {diagnostic.message}", file=sys.stderr)
    sys.stdout.write(result.text)


if __name__ == "__main__":
    try:
        main()
    except ChezmoiModifyError as error:
        sys.exit(f"modify_private_settings.json: {error}")
