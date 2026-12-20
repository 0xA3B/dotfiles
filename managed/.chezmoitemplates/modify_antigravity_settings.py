#!/usr/bin/env -S uv run --quiet --script
# /// script
# requires-python = ">=3.15,<3.16"
# ///
"""Apply the Antigravity CLI settings Overlay directory.

Managed arrays replace live entries so revoked grants, domains, and writable paths
disappear on apply, while unmanaged keys such as model, gcp, and trustedWorkspaces
stay intact.

A modify script uses this body through a one-line template that includes this file
by name, and chezmoi renders this file as a template, so it must not contain template
delimiters. The script's overlay directory holds the managed overlays:
``modify_private_settings.json.tmpl`` reads ``settings.json.d/`` beside it in the
primary source and in each active secondary source. Design:
docs/adr/0002-primary-source-composes-overlay-directories.md.
"""

import os
import sys
from pathlib import Path

source = os.environ.get("CHEZMOI_SOURCE_DIR", "")
if not source:
    sys.exit("modify script: CHEZMOI_SOURCE_DIR is not set")
sys.path.insert(0, str(Path(source).parent / "tools"))

from chezmoi_modify.runtime import run_json_settings

if __name__ == "__main__":
    run_json_settings(unordered_string_arrays=True, ensure_ascii=False)
