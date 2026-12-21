"""Merge helpers for TOML Managed and Removal overlays."""

import math
from copy import deepcopy
from datetime import date, datetime, time
lazy from collections.abc import Mapping, Sequence
lazy from typing import TypeIs

import tomlkit
from tomlkit.container import Container, OutOfOrderTableProxy
from tomlkit.exceptions import TOMLKitError
from tomlkit.items import AoT, Array, InlineTable, Item, Key, Table

from chezmoi_modify.diagnostics import Diagnostic, MergeResult
from chezmoi_modify.exceptions import ChezmoiModifyError
from chezmoi_modify.policy import DEFAULT_POLICY, MergePolicy
from chezmoi_modify.removal import check_unset_entry, unset_target

type _IdentityConfig = Mapping[str, tuple[str, ...]]
type _IdentityPathConfig = dict[tuple[str, ...], tuple[str, ...]]
# Stands in for an unset__ Removal overlay entry, which matches any live value.
_UNSET = object()
# A TOML document or one of its standard tables, the containers that overlays merge into.
type _TomlTable = Container | Table


def merge_toml_overlay(
    live: str,
    managed: str,
    *,
    removals: Sequence[tuple[str, str]] = (),
    policy: MergePolicy = DEFAULT_POLICY,
    array_table_identity: _IdentityConfig | None = None,
) -> MergeResult:
    """Apply an authoritative TOML overlay to live TOML text.

    Each (label, text) Removal overlay matches exact live values, except that an
    ``unset__<key> = true`` entry deletes ``<key>`` whatever its value. Standard tables
    select nested keys. Arrays and inline tables match as a whole. Raise
    ChezmoiModifyError if a deletion would create a match on the next apply.
    Managed settings always win, regardless of the removal file's position.
    Standard tables merge recursively. Managed inline tables are atomic unless
    their path requests a merge. Exact paths replace the entire live value,
    overriding any array identity for that path. Merged arrays append missing
    entries of the same container type or replace an incompatible live value.
    """
    live_doc = _parse_toml(live, "live")
    managed_doc = _parse_managed_toml(managed, "managed")
    identity_config = _normalize_identity_config(array_table_identity or {})
    _validate_managed_overlay(managed_doc, identity_config=identity_config, policy=policy)
    diagnostics: list[Diagnostic] = []
    if not managed_doc and not removals:
        return MergeResult(
            text=_ensure_one_trailing_newline(tomlkit.dumps(live_doc)),
            diagnostics=(
                Diagnostic(
                    severity="warning",
                    message="managed TOML overlay is empty",
                ),
            ),
        )

    rules = []
    for label, text in removals:
        removed = _parse_managed_toml(text, label)
        try:
            _validate_managed_overlay(removed, identity_config={})
        except (ChezmoiModifyError, TOMLKitError) as error:
            msg = f"{label}: {error}"
            raise ChezmoiModifyError(msg) from error
        _validate_removal(removed, label)
        rules.append(removed)

    try:
        _remove_matches(live_doc, rules, managed_doc, policy, ())
        _merge_table(
            live_doc,
            managed_doc,
            path=(),
            identity_config=identity_config,
            policy=policy,
            diagnostics=diagnostics,
        )
    except TOMLKitError as error:
        msg = f"live TOML could not be merged: {error}"
        raise ChezmoiModifyError(msg) from error

    return MergeResult(
        text=_ensure_one_trailing_newline(tomlkit.dumps(live_doc)),
        diagnostics=tuple(diagnostics),
    )


def _remove_matches(
    live: _TomlTable | InlineTable,
    rules: Sequence[_TomlTable],
    managed: _TomlTable | None,
    policy: MergePolicy,
    path: tuple[str, ...],
) -> None:
    """Check all whole-value matches before any nested rule can change the value."""
    by_key: dict[str, list[object]] = {}
    for rule in rules:
        for key, value in rule.items():
            target = unset_target(str(key))
            if target is None:
                by_key.setdefault(str(key), []).append(value)
            else:
                by_key.setdefault(target, []).append(_UNSET)

    for key, candidates in by_key.items():
        if key not in live:
            continue
        owned = managed.get(key) if managed is not None else None
        key_path = (*path, key)
        if owned is not None and (
            policy.paths.get(key_path) == "exact" or not _is_mergeable_table(owned)
        ):
            continue
        if owned is None and _UNSET in candidates:
            del live[key]
            continue
        current = live[key]
        whole = [v for v in candidates if v is not _UNSET and not _is_mergeable_table(v)]
        if owned is None and any(_same_toml_value(current, v) for v in whole):
            del live[key]
            continue
        nested = [v for v in candidates if _is_mergeable_table(v)]
        if not nested or not current:
            continue
        if isinstance(current, OutOfOrderTableProxy):
            # Never mutate a proxy. Keep the original layout when nothing matched.
            grouped = _grouped_table(live, key)
            if not _same_toml_value(current, grouped):
                msg = f"cannot group live TOML table {key} without changing values"
                raise ChezmoiModifyError(msg)
            _remove_matches(grouped, nested, owned, policy, key_path)
            if _same_toml_value(current, grouped):
                continue
            if not grouped:
                del live[key]
            elif isinstance(live, InlineTable):
                live[key] = _as_inline_table(grouped)
            else:
                live[key] = grouped
        elif isinstance(current, Table | InlineTable):
            _remove_matches(current, nested, owned, policy, key_path)
            if not current:
                del live[key]
        if owned is None and key in live and any(_same_toml_value(live[key], v) for v in whole):
            msg = f"overlapping TOML removals would delete {key} on the next apply"
            raise ChezmoiModifyError(msg)


def _validate_removal(
    table: _TomlTable | InlineTable | OutOfOrderTableProxy, label: str, *, inline: bool = False
) -> None:
    """Check unset__ entries. Inline tables match as a whole, so they cannot hold one."""
    for key, value in table.items():
        name = str(key)
        if unset_target(name) is not None:
            if inline:
                msg = f"{label}: {name} needs a dotted key or standard table, not an inline table"
                raise ChezmoiModifyError(msg)
            plain = value.unwrap() if isinstance(value, Item) else value
            check_unset_entry(name, plain, table, label)
        elif isinstance(value, Table | InlineTable | OutOfOrderTableProxy):
            _validate_removal(value, label, inline=inline or isinstance(value, InlineTable))


def _as_inline_table(table: Table) -> InlineTable:
    """Keep dotted children valid when replacing a split table inside an inline table."""
    inline = tomlkit.inline_table()
    for key, value in table.items():
        inline[key] = _as_inline_table(value) if isinstance(value, Table) else value
    return inline


def coalesce_toml_tables(live: str, keys: set[str]) -> MergeResult:
    """Group split tables under selected top-level keys, leaving other sections alone.

    Raise ChezmoiModifyError if the live TOML is invalid or the tables cannot be
    grouped without changing values.
    """
    document = _parse_toml(live, "live")
    try:
        for key in sorted(keys.intersection(document)):
            _group_fragments(document, key)
        grouped = tomlkit.dumps(document)
        if grouped != live and _canonical(_parse_toml(grouped, "grouped")) != _canonical(
            _parse_toml(live, "live")
        ):
            msg = "cannot group interleaved TOML tables without changing live values"
            raise ChezmoiModifyError(msg)
    except TOMLKitError as error:
        msg = f"live TOML could not be grouped: {error}"
        raise ChezmoiModifyError(msg) from error
    return MergeResult(text=grouped, diagnostics=())


def _group_fragments(parent: _TomlTable, key: str) -> None:
    value = parent[key]
    if isinstance(value, OutOfOrderTableProxy):
        _rebuild_table(parent, key)
    elif isinstance(value, Table):
        for child in list(value):
            _group_fragments(value, str(child))


def compose_toml_overlays(
    overlays: Sequence[tuple[str, str]],
    *,
    array_table_identity: _IdentityConfig | None = None,
) -> str:
    """Compose ``(label, text)`` TOML overlays, in order, into one TOML overlay.

    Standard tables merge recursively. In an array of tables named in
    ``array_table_identity``, a later entry merges into the earlier entry with the same
    identity and other entries append, and inline arrays concatenate without duplicates,
    so a later overlay adds entries to those without removing any. The later overlay
    replaces every other value: scalars, inline tables, arrays of tables without an
    identity, and values whose type differs between overlays. An overlay that does not
    parse raises an error that names its label.
    """
    identity_config = _normalize_identity_config(array_table_identity or {})
    composed = tomlkit.document()
    for label, text in overlays:
        overlay = _parse_managed_toml(text, label)
        _validate_managed_overlay(overlay, identity_config=identity_config)
        _compose_table(composed, overlay, path=(), identity_config=identity_config)
    return tomlkit.dumps(composed)


def _compose_table(
    base: _TomlTable,
    overlay: _TomlTable,
    *,
    path: tuple[str, ...],
    identity_config: _IdentityPathConfig,
) -> None:
    for key, value in overlay.items():
        key_path = (*path, str(key))
        base_value = base.get(key)
        if key_path in identity_config:
            if not isinstance(value, AoT):
                msg = f"managed TOML path {'.'.join(key_path)} must be an array of tables"
                raise ChezmoiModifyError(msg)
            identity_fields = identity_config[key_path]
            if base_value is None:
                base[key] = deepcopy(value)
                continue
            for entry in value.body:
                identity = _entry_identity(entry, identity_fields, key_path)
                match = next(
                    (
                        base_entry
                        for base_entry in base_value
                        if _entry_matches_identity(base_entry, identity_fields, identity)
                    ),
                    None,
                )
                if match is None:
                    base_value.append(deepcopy(entry))
                else:
                    _compose_table(match, entry, path=key_path, identity_config=identity_config)
        elif _is_mergeable_table(base_value) and _is_mergeable_table(value):
            _compose_table(base_value, value, path=key_path, identity_config=identity_config)
        elif isinstance(base_value, Array) and isinstance(value, Array):
            _append_missing(base_value, value)
        else:
            # Composition writes even an equal value, because a later overlay merges differently
            # into, for example, a standard table than into an inline table.
            base[key] = deepcopy(_raw_item(overlay, str(key)))


def _validate_managed_overlay(
    overlay: Container,
    *,
    identity_config: _IdentityPathConfig,
    policy: MergePolicy = DEFAULT_POLICY,
) -> None:
    """Reject a managed overlay with an interleaved table or an invalid identity path.

    Validating the whole overlay first covers tables that a merge or composition copies whole.
    The overlay's dotted-key tables are then rewritten as standard tables, so the merge copies
    and reads only standard tables from it.
    """
    _reject_interleaved_tables(overlay, path=())
    _validate_identity_paths(overlay, path=(), identity_config=identity_config, policy=policy)
    _standardize_tables(overlay, policy, ())


def _reject_interleaved_tables(table: _TomlTable, *, path: tuple[str, ...]) -> None:
    for key, value in table.items():
        key_path = (*path, str(key))
        _reject_interleaved_table(table, str(key), value, "managed", key_path)
        if isinstance(value, AoT):
            for entry in value.body:
                _reject_interleaved_tables(entry, path=key_path)
        # A table set only through dotted keys cannot hold a table declared by a header.
        elif _is_mergeable_table(value):
            _reject_interleaved_tables(value, path=key_path)


def _validate_identity_paths(
    table: _TomlTable | OutOfOrderTableProxy,
    *,
    path: tuple[str, ...],
    identity_config: _IdentityPathConfig,
    policy: MergePolicy,
) -> None:
    for key, value in table.items():
        key_path = (*path, str(key))
        if policy.paths.get(key_path) == "exact":
            continue
        if key_path in identity_config:
            if not isinstance(value, AoT):
                msg = f"managed TOML path {'.'.join(key_path)} must be an array of tables"
                raise ChezmoiModifyError(msg)
            _validate_managed_identities(value, identity_config[key_path], key_path)
            for entry in value.body:
                _validate_identity_paths(
                    entry, path=key_path, identity_config=identity_config, policy=policy
                )
        # Several dotted keys under one table, such as `tool.other = 2` and `tool.index = 1`, make
        # that table an OutOfOrderTableProxy, which can still hold an identity path.
        elif _is_mergeable_table(value) or isinstance(value, OutOfOrderTableProxy):
            _validate_identity_paths(
                value, path=key_path, identity_config=identity_config, policy=policy
            )


def _reject_interleaved_table(
    parent: _TomlTable, key: str, value: object, source: str, path: tuple[str, ...]
) -> None:
    # tomlkit returns a table whose declarations interleave with other tables as an
    # OutOfOrderTableProxy, and writes through one can corrupt the document or lose changes.
    if not isinstance(value, OutOfOrderTableProxy) or _is_set_through_dotted_keys(parent, key):
        return
    msg = (
        f"{source} TOML table {'.'.join(path)} is declared in interleaved parts; "
        "declare it in one place so the managed overlay can be merged"
    )
    raise ChezmoiModifyError(msg)


def _parse_toml(text: str, label: str) -> Container:
    # tomlkit appends a new array table entry right after the last value, so text that ends
    # without a line break would join that value and the new header on one line. A bare
    # carriage return is left for the parser to reject.
    if text and not text.endswith(("\n", "\r")):
        text += "\n"
    # tomlkit raises KeyAlreadyPresent rather than a ParseError for some invalid input, such as
    # a key repeated inside an inline table.
    try:
        return tomlkit.parse(text)
    except TOMLKitError as error:
        msg = f"{label} TOML could not be parsed: {error}"
        raise ChezmoiModifyError(msg) from error


def _parse_managed_toml(text: str, label: str) -> Container:
    """Parse a managed overlay and read it in full, since a merge reads every part of it.

    tomlkit parses some valid layouts but raises when it later reads them, such as an array
    table entry that a later header extends after another table.
    """
    document = _parse_toml(text, label)
    try:
        document.unwrap()
    except TOMLKitError as error:
        msg = f"{label} TOML could not be read: {error}"
        raise ChezmoiModifyError(msg) from error
    return document


def _normalize_identity_config(identity_config: _IdentityConfig) -> _IdentityPathConfig:
    return {
        tuple(path.split(".")): identity_fields for path, identity_fields in identity_config.items()
    }


def _merge_table(
    live_table: _TomlTable,
    managed_table: _TomlTable,
    *,
    path: tuple[str, ...],
    identity_config: _IdentityPathConfig,
    policy: MergePolicy,
    diagnostics: list[Diagnostic],
) -> None:
    for key, managed_value in managed_table.items():
        key_path = (*path, str(key))
        operation = policy.paths.get(key_path)
        if operation == "exact":
            current = live_table.get(key)
            _reject_interleaved_table(live_table, str(key), current, "live", key_path)
            _write_value(live_table, str(key), current, _raw_item(managed_table, str(key)))
            continue
        if key_path in identity_config:
            _merge_array_table(
                live_table,
                str(key),
                managed_value,
                identity_fields=identity_config[key_path],
                identity_path=key_path,
                identity_config=identity_config,
                policy=policy,
                diagnostics=diagnostics,
            )
            continue

        live_value = live_table.get(key)
        _reject_interleaved_table(live_table, str(key), live_value, "live", key_path)
        if (
            (operation or policy.arrays) == "merge"
            and isinstance(managed_value, Array | AoT)
            and isinstance(live_value, type(managed_value))
        ):
            _append_missing(live_value, managed_value)
            continue
        if _is_mergeable_table(managed_value):
            # Merge into a live inline table instead of replacing it, so local keys survive.
            if isinstance(live_value, InlineTable):
                live_table[key] = dict(live_value)
                live_value = live_table.get(key)
            live_value = _standardize_dotted_table(live_table, str(key), live_value)
        if _is_mergeable_table(live_value) and _is_mergeable_table(managed_value):
            _merge_table(
                live_value,
                managed_value,
                path=key_path,
                identity_config=identity_config,
                policy=policy,
                diagnostics=diagnostics,
            )
            continue

        _write_value(live_table, str(key), live_value, _raw_item(managed_table, str(key)))


def _merge_array_table(
    live_table: _TomlTable,
    key: str,
    managed_value: object,
    *,
    identity_fields: tuple[str, ...],
    identity_path: tuple[str, ...],
    identity_config: _IdentityPathConfig,
    policy: MergePolicy,
    diagnostics: list[Diagnostic],
) -> None:
    if not isinstance(managed_value, AoT):
        msg = f"managed TOML path {'.'.join(identity_path)} must be an array of tables"
        raise ChezmoiModifyError(msg)

    live_value = live_table.get(key)
    if live_value is None:
        live_table[key] = deepcopy(managed_value)
        return
    if not isinstance(live_value, AoT):
        msg = f"live TOML path {'.'.join(identity_path)} must be an array of tables"
        raise ChezmoiModifyError(msg)

    for managed_entry in managed_value.body:
        identity = _entry_identity(managed_entry, identity_fields, identity_path)
        first_match: Table | None = None
        duplicate_indexes: list[int] = []
        for index, live_entry in enumerate(live_value.body):
            if _entry_matches_identity(live_entry, identity_fields, identity):
                if first_match is None:
                    first_match = live_entry
                else:
                    duplicate_indexes.append(index)

        if first_match is None:
            live_value.append(deepcopy(managed_entry))
            continue

        _merge_table(
            first_match,
            managed_entry,
            path=identity_path,
            identity_config=identity_config,
            policy=policy,
            diagnostics=diagnostics,
        )
        if duplicate_indexes:
            diagnostics.append(
                Diagnostic(
                    severity="warning",
                    message=(
                        f"removed {len(duplicate_indexes)} duplicate live TOML "
                        f"array table entry at {'.'.join(identity_path)} "
                        f"for identity {identity!r}"
                    ),
                ),
            )
        for index in reversed(duplicate_indexes):
            del live_value[index]


def _validate_managed_identities(
    managed_entries: AoT,
    identity_fields: tuple[str, ...],
    identity_path: tuple[str, ...],
) -> None:
    seen_identities: set[tuple[object, ...]] = set()
    for managed_entry in managed_entries.body:
        identity = _entry_identity(managed_entry, identity_fields, identity_path)
        if identity in seen_identities:
            msg = (
                "managed TOML array table contains duplicate managed identity "
                f"at {'.'.join(identity_path)}: {identity!r}"
            )
            raise ChezmoiModifyError(msg)
        seen_identities.add(identity)


def _entry_identity(
    entry: Table,
    identity_fields: tuple[str, ...],
    identity_path: tuple[str, ...],
) -> tuple[object, ...]:
    values: list[object] = []
    for field in identity_fields:
        if field not in entry:
            msg = (
                f"managed TOML array table at {'.'.join(identity_path)} "
                f"missing identity key: {field}"
            )
            raise ChezmoiModifyError(msg)
        value = entry[field]
        try:
            hash(value)
        except TypeError as error:
            msg = (
                f"managed TOML array table identity key {field} at {'.'.join(identity_path)} "
                "must be a single value, not an array or table"
            )
            raise ChezmoiModifyError(msg) from error
        # NaN never equals itself, so a NaN identity could never match the entry it created.
        if isinstance(value, float) and math.isnan(value):
            msg = (
                f"managed TOML array table identity key {field} at {'.'.join(identity_path)} "
                "must not be NaN"
            )
            raise ChezmoiModifyError(msg)
        values.append(value)
    return tuple(values)


def _entry_matches_identity(
    entry: Table,
    identity_fields: tuple[str, ...],
    identity: tuple[object, ...],
) -> bool:
    return all(
        field in entry and entry[field] == identity[index]
        for index, field in enumerate(identity_fields)
    )


def _raw_item(table: _TomlTable, key: str) -> object:
    # Reading a table as a mapping returns booleans as plain bool values, without the comment.
    container = table if isinstance(table, Container) else table.value
    return container.item(key)


def _write_value(table: _TomlTable, key: str, current: object, item: object) -> None:
    """Write a managed item over the current value unless both hold the same TOML value.

    Skipping an unchanged value keeps the live text, such as a hex integer or the blank lines
    around an array of tables, so applying an overlay again changes nothing. When tomlkit replaces
    a scalar value in place, it keeps the current comment if the managed item has none.
    """
    if current is not None and _same_toml_value(current, item):
        return
    table[key] = deepcopy(item)


def _append_missing(base: Array | AoT, entries: Array | AoT) -> None:
    for item in entries:
        if not any(_same_toml_value(item, entry) for entry in base):
            base.append(deepcopy(item))


def _same_toml_value(left: object, right: object) -> bool:
    return _canonical(left) == _canonical(right)


def _canonical(value: object, *, in_inline: bool = False) -> object:
    """Return a comparable form that differs wherever the TOML value or its container form does.

    Container forms count because composition treats inline tables and inline arrays as
    single values but merges into standard tables and identified arrays of tables.
    """
    if isinstance(value, InlineTable | Container | Table | OutOfOrderTableProxy):
        # Dotted children inside an inline table can appear as standard tables in tomlkit.
        inline = in_inline or isinstance(value, InlineTable)
        kind = "inline-table" if inline else "table"
        return (kind, sorted((str(k), _canonical(v, in_inline=inline)) for k, v in value.items()))
    if isinstance(value, AoT):
        return ("array-of-tables", [_canonical(entry) for entry in value.body])
    if isinstance(value, list):
        return ("array", [_canonical(item) for item in value])
    plain = value.unwrap() if isinstance(value, Item) else value
    # Python equality treats `-0.0` and `0.0` as equal and NaN as unequal to itself, compares
    # datetimes as instants regardless of offset, and keeps only microseconds; TOML keeps all of
    # these apart. bool is a subclass of int, so the type name also separates TOML `1` from `true`.
    if isinstance(plain, float):
        return ("float", repr(plain), math.copysign(1.0, plain))
    if isinstance(plain, datetime | date | time):
        text = value.as_string() if isinstance(value, Item) else plain.isoformat()
        return (type(plain).__name__, text)
    return (type(plain).__name__, plain)


def _is_mergeable_table(value: object) -> TypeIs[Table]:
    return isinstance(value, Table) and not isinstance(value, AoT)


def _body(table: _TomlTable | InlineTable) -> list[tuple[Key | None, Item]]:
    return table.body if isinstance(table, Container) else table.value.body


def _is_set_through_dotted_keys(parent: _TomlTable, key: str) -> bool:
    fragments = [fragment for fragment, _ in _body(parent) if fragment and fragment.key == key]
    return bool(fragments) and all(fragment.is_dotted() for fragment in fragments)


def _standardize_dotted_table(parent: _TomlTable, key: str, value: object) -> object:
    """Rewrite a table set only through dotted keys as a standard table and return it.

    tomlkit writes a table added below a dotted key without the path above that key, and returns
    a table spread over several dotted keys as an OutOfOrderTableProxy, which it cannot copy or
    update reliably.
    """
    if not isinstance(value, Table | OutOfOrderTableProxy):
        return value
    if not _is_set_through_dotted_keys(parent, key):
        return value
    return _rebuild_table(parent, key)


def _rebuild_table(parent: _TomlTable, key: str) -> object:
    parent[key] = _grouped_table(parent, key)
    return parent.get(key)


def _grouped_table(parent: _TomlTable | InlineTable, key: str) -> Table:
    entries = [
        *fragment.value.body
        for fragment_key, fragment in _body(parent)
        if fragment_key and fragment_key.key == key and isinstance(fragment, Table)
    ]
    return _standard_table(entries)


def _standardize_tables(table: _TomlTable, policy: MergePolicy, path: tuple[str, ...]) -> None:
    for key in list(table.keys()):
        key_path = (*path, str(key))
        value = _standardize_dotted_table(table, key, table.get(key))
        # Promote explicitly merged inline tables before checking removal ownership.
        if isinstance(value, InlineTable) and policy.paths.get(key_path) == "merge":
            table[key] = dict(value)
            value = table[key]
        if isinstance(value, Table):
            _standardize_tables(value, policy, key_path)
        elif isinstance(value, AoT):
            for entry in value.body:
                _standardize_tables(entry, policy, key_path)


def _standard_table(entries: list[tuple[Key | None, Item]]) -> Table:
    """Build a standard table from a table body's raw entries, merging same-named subtables.

    Copying raw items keeps each value's original text and comment, which reading the table as a
    mapping loses for some types, such as booleans.
    """
    # An implicit super table inserted into a parsed table renders its children's headers
    # without the parent's path, so every rebuilt table is explicit.
    table = tomlkit.table(is_super_table=False)
    subtables: dict[str, list[tuple[Key | None, Item]]] = {}
    for key, item in entries:
        if key is not None and isinstance(item, Table):
            subtables.setdefault(key.key, []).extend(item.value.body)
        else:
            table.append(key.key if key is not None else None, deepcopy(item))
    for name, subtable_entries in subtables.items():
        table.append(name, _standard_table(subtable_entries))
    return table


def _ensure_one_trailing_newline(text: str) -> str:
    if text == "":
        return ""
    return text.rstrip("\n") + "\n"
