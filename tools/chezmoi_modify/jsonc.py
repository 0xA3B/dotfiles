"""Merge helpers for JSONC managed overlays.

JSONC comments and trailing commas are accepted as input. Changes emit canonical
JSON, while semantic no-ops preserve the original live text.
"""

import json
from copy import deepcopy
from typing import Any, cast
lazy from collections.abc import Sequence

from chezmoi_modify.diagnostics import MergeResult
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.policy import DEFAULT_POLICY, MergePolicy
from chezmoi_modify.removal import check_unset_entry, unset_target


def merge_jsonc_overlay(
    live: str,
    managed: str,
    *,
    policy: MergePolicy = DEFAULT_POLICY,
    removals: Sequence[tuple[str, str]] = (),
    unordered_string_arrays: bool = False,
    ensure_ascii: bool = True,
) -> MergeResult:
    """Apply an authoritative JSONC object overlay to live JSONC text.

    Removal overlays select nested keys and match arrays as a whole. An
    ``unset__<key>: true`` entry deletes ``<key>`` whatever its value. A managed
    setting always wins. Merged arrays retain live entries in order and append
    missing managed entries. Exact objects and arrays replace the live subtree.

    With ``unordered_string_arrays``, a managed array of strings that holds the same
    entries as the live array keeps the live order, so a different order alone never
    rewrites the file. Arrays of other values still compare in order. With
    ``ensure_ascii=False``, a rewrite writes non-ASCII characters literally instead of
    as Unicode escape sequences.
    """
    live_doc = _parse_jsonc_object(live, "live", default_empty=True)
    managed_doc = _parse_jsonc_object(managed, "managed", default_empty=True)

    original_doc = deepcopy(live_doc)
    for label, text in removals:
        rule = _parse_jsonc_object(text, label, default_empty=True)
        _validate_removal(rule, label)
        _remove_matches(live_doc, rule, managed_doc)
    _merge_object(
        live_doc,
        managed_doc,
        policy=policy,
        unordered_string_arrays=unordered_string_arrays,
    )
    if _same_value(live_doc, original_doc):
        return MergeResult(text=live, diagnostics=())
    return MergeResult(text=_dump_json(live_doc, ensure_ascii=ensure_ascii), diagnostics=())


def compose_jsonc_overlays(overlays: Sequence[tuple[str, str]]) -> str:
    """Compose ``(label, text)`` JSONC overlays, in order, into one JSON overlay.

    Later overlays win for scalars, objects merge recursively, and arrays concatenate
    without duplicates, so a later overlay can add entries but never remove them. An
    overlay that does not parse raises an error that names its label.
    """
    composed: dict[str, Any] = {}
    policy = MergePolicy(arrays="merge")
    for label, text in overlays:
        _merge_object(
            composed,
            _parse_jsonc_object(text, label, default_empty=True),
            policy=policy,
            unordered_string_arrays=False,
        )
    return json.dumps(composed)


def _validate_removal(rule: dict[str, Any], label: str) -> None:
    for key, value in rule.items():
        if unset_target(key) is not None:
            check_unset_entry(key, value, rule, label)
        elif isinstance(value, dict):
            _validate_removal(value, label)


def _remove_matches(live: dict[str, Any], rule: dict[str, Any], managed: dict[str, Any]) -> None:
    for key, retired in rule.items():
        target = unset_target(key)
        if target is not None:
            if target in live and target not in managed:
                del live[target]
            continue
        if key not in live:
            continue
        current = live[key]
        if isinstance(retired, dict):
            if isinstance(current, dict) and current:
                owned = managed.get(key)
                _remove_matches(current, retired, owned if isinstance(owned, dict) else {})
                if not current and key not in managed:
                    del live[key]
        elif key not in managed and _same_value(current, retired):
            del live[key]


def _parse_jsonc_object(text: str, label: str, *, default_empty: bool) -> dict[str, Any]:
    normalized = _strip_trailing_commas(_strip_jsonc_comments(text)).strip()
    if not normalized and default_empty:
        return {}
    try:
        value = json.loads(normalized)
    except json.JSONDecodeError as error:
        msg = f"{label} JSONC could not be parsed: {error}"
        raise ChezmoiModifyError(msg) from error
    if not isinstance(value, dict):
        msg = f"{label} JSONC must contain an object at the document root"
        raise ChezmoiModifyError(msg)
    return value


def _merge_object(
    live: dict[str, Any],
    managed: dict[str, Any],
    *,
    policy: MergePolicy,
    unordered_string_arrays: bool,
    path: tuple[str, ...] = (),
) -> None:
    for key, managed_value in managed.items():
        live_value = live.get(key)
        operation = policy.paths.get((*path, key))
        if operation == "exact":
            live[key] = deepcopy(managed_value)
            continue
        if isinstance(live_value, dict) and isinstance(managed_value, dict):
            _merge_object(
                live_value,
                managed_value,
                policy=policy,
                unordered_string_arrays=unordered_string_arrays,
                path=(*path, key),
            )
            continue
        if (
            (operation or policy.arrays) == "merge"
            and isinstance(live_value, list)
            and isinstance(managed_value, list)
        ):
            _append_missing(live_value, managed_value)
            continue
        if unordered_string_arrays and _same_string_set(live_value, managed_value):
            continue
        live[key] = deepcopy(managed_value)


def _same_value(left: object, right: object) -> bool:
    """Compare JSON values recursively without treating booleans as numbers."""
    if isinstance(left, dict) and isinstance(right, dict):
        other = cast(dict[object, object], right)
        return left.keys() == other.keys() and all(
            _same_value(v, other[k]) for k, v in left.items()
        )
    if isinstance(left, list) and isinstance(right, list):
        return len(left) == len(right) and all(
            _same_value(a, b) for a, b in zip(left, right, strict=True)
        )
    return isinstance(left, bool) == isinstance(right, bool) and left == right


def _append_missing(base: list[Any], entries: list[Any]) -> None:
    for item in entries:
        if not any(_same_value(item, current) for current in base):
            base.append(deepcopy(item))


def _same_string_set(live_value: object, managed_value: object) -> bool:
    if not isinstance(live_value, list) or not isinstance(managed_value, list):
        return False
    live_strings = [item for item in live_value if isinstance(item, str)]
    managed_strings = [item for item in managed_value if isinstance(item, str)]
    return (
        len(live_strings) == len(live_value)
        and len(managed_strings) == len(managed_value)
        and sorted(live_strings) == sorted(managed_strings)
    )


def _dump_json(value: dict[str, Any], *, ensure_ascii: bool = True) -> str:
    return f"{json.dumps(value, indent=2, ensure_ascii=ensure_ascii)}\n"


def _strip_jsonc_comments(text: str) -> str:
    result: list[str] = []
    index = 0
    in_string = False
    escape = False

    while index < len(text):
        char = text[index]
        next_char = text[index + 1] if index + 1 < len(text) else ""

        if in_string:
            result.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            index += 1
            continue

        if char == '"':
            in_string = True
            result.append(char)
            index += 1
            continue

        if char == "/" and next_char == "/":
            index += 2
            while index < len(text) and text[index] not in "\r\n":
                index += 1
            continue

        if char == "/" and next_char == "*":
            index += 2
            while index < len(text) - 1:
                if text[index] == "*" and text[index + 1] == "/":
                    index += 2
                    break
                if text[index] in "\r\n":
                    result.append(text[index])
                index += 1
            continue

        result.append(char)
        index += 1

    return "".join(result)


def _strip_trailing_commas(text: str) -> str:
    result: list[str] = []
    index = 0
    in_string = False
    escape = False

    while index < len(text):
        char = text[index]

        if in_string:
            result.append(char)
            if escape:
                escape = False
            elif char == "\\":
                escape = True
            elif char == '"':
                in_string = False
            index += 1
            continue

        if char == '"':
            in_string = True
            result.append(char)
            index += 1
            continue

        if char == ",":
            lookahead = index + 1
            while lookahead < len(text) and text[lookahead].isspace():
                lookahead += 1
            if lookahead < len(text) and text[lookahead] in "}]":
                index += 1
                continue

        result.append(char)
        index += 1

    return "".join(result)
