"""Standard streams and source selection shared by chezmoi Modify scripts."""

import os
import sys
lazy from collections.abc import Callable

from chezmoi_modify.diagnostics import MergeResult
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.jsonc import compose_jsonc_overlays, merge_jsonc_overlay
from chezmoi_modify.policy import DEFAULT_POLICY, MergePolicy
from chezmoi_modify.source import read_overlay_directory, read_single_overlay


def run_modify(merge: Callable[[str, str], MergeResult]) -> None:
    """Pass stdin and the required CHEZMOI_SOURCE_FILE to the merge function.

    Print diagnostics to stderr and write stdout only after success. A missing
    path or ChezmoiModifyError exits with a message. Other exceptions propagate.
    """
    script = os.environ.get("CHEZMOI_SOURCE_FILE", "")
    if not script:
        sys.exit("modify script: CHEZMOI_SOURCE_FILE is not set")
    try:
        result = merge(sys.stdin.read(), script)
    except ChezmoiModifyError as error:
        sys.exit(f"{script}: {error}")
    for diagnostic in result.diagnostics:
        print(f"{diagnostic.severity}: {diagnostic.message}", file=sys.stderr)
    sys.stdout.write(result.text)


def run_json_settings(
    filename: str | None = None,
    *,
    policy: MergePolicy = DEFAULT_POLICY,
    unordered_string_arrays: bool = False,
    ensure_ascii: bool = True,
) -> None:
    """Apply an Overlay directory or a .managed sibling and its Removal overlays.

    Uses run_modify's stream and error contract. Rewrites use ASCII escapes
    by default. Pass ensure_ascii=False to keep Unicode characters literal.
    """

    def merge(live: str, script: str) -> MergeResult:
        if filename is None:
            overlays = read_overlay_directory(script)
            managed = compose_jsonc_overlays(overlays.managed)
            removals = overlays.removals
        else:
            managed, removals = read_single_overlay(script, filename)
        return merge_jsonc_overlay(
            live,
            managed,
            removals=removals,
            policy=policy,
            unordered_string_arrays=unordered_string_arrays,
            ensure_ascii=ensure_ascii,
        )

    run_modify(merge)
