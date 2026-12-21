"""Key directives shared by the structured Removal overlay formats.

A Removal overlay entry normally deletes a live key only when its value matches.
An entry named ``unset__<key>`` with the value ``true`` deletes ``<key>`` whatever
its live value. Managed settings still win over both kinds of entry.
"""

lazy from collections.abc import Container

from chezmoi_modify.exceptions import ChezmoiModifyError

UNSET_PREFIX = "unset__"


def unset_target(key: str) -> str | None:
    """Return the key an ``unset__`` directive deletes, or None for a plain key."""
    return key.removeprefix(UNSET_PREFIX) if key.startswith(UNSET_PREFIX) else None


def check_unset_entry(key: str, value: object, siblings: Container[str], label: str) -> None:
    """Raise ChezmoiModifyError for an ``unset__`` entry that is malformed or has a plain twin.

    A valid entry names a key after the prefix and has the value ``true``.

    ``value`` must already be a plain Python value. ``siblings`` holds the other keys
    at the same level.
    """
    target = key.removeprefix(UNSET_PREFIX)
    if not target:
        raise ChezmoiModifyError(f"{label}: {key} needs a key name after the prefix")
    if value is not True:
        raise ChezmoiModifyError(f"{label}: {key} must be true")
    if target in siblings:
        raise ChezmoiModifyError(f"{label}: {key} conflicts with {target} at the same level")
