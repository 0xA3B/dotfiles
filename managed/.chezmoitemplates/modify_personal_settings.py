#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.15,<3.16"
# ///
"""Apply personal settings, retaining local restrictions in permission arrays."""

import os
import sys
from pathlib import Path


def add_helper_path() -> None:
    """Add the repo helper library to sys.path."""
    chezmoi_source_dir = os.environ.get("CHEZMOI_SOURCE_DIR")
    if chezmoi_source_dir is None:
        sys.exit("modify_personal_settings: CHEZMOI_SOURCE_DIR is not set")
    sys.path.insert(0, str(Path(chezmoi_source_dir).parent / "tools"))


add_helper_path()

from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.jsonc import compose_jsonc_overlays, merge_jsonc_overlay
from chezmoi_modify.source import read_source_template_text


def main() -> None:
    """Keep local array entries, including deny rules, when adding managed settings."""
    script = os.environ.get("CHEZMOI_SOURCE_FILE", "")
    if not script:
        sys.exit("modify_personal_settings: CHEZMOI_SOURCE_FILE is not set")
    path = Path(script).with_name("settings.managed.json.tmpl")
    live = sys.stdin.read()
    managed = read_source_template_text(str(path))
    combined = compose_jsonc_overlays([("live", live), (str(path), managed)])
    result = merge_jsonc_overlay(live, combined, ensure_ascii=False)
    for diagnostic in result.diagnostics:
        print(f"{diagnostic.severity}: {diagnostic.message}", file=sys.stderr)
    sys.stdout.write(result.text)


if __name__ == "__main__":
    try:
        main()
    except ChezmoiModifyError as error:
        sys.exit(f"{os.environ.get('CHEZMOI_SOURCE_FILE', 'modify script')}: {error}")
