#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.15,<3.16"
# ///
"""Apply personal settings, retaining local restrictions in permission arrays."""

import os
import sys
from pathlib import Path

source = os.environ.get("CHEZMOI_SOURCE_DIR", "")
if not source:
    sys.exit("modify script: CHEZMOI_SOURCE_DIR is not set")
sys.path.insert(0, str(Path(source).parent / "tools"))

from chezmoi_modify.policy import MergePolicy
from chezmoi_modify.runtime import run_json_settings

if __name__ == "__main__":
    run_json_settings(
        "settings.managed.json.tmpl", policy=MergePolicy(arrays="merge"), ensure_ascii=False
    )
