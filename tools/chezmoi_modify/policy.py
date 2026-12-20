"""Ownership of composed settings when applying them to a live target."""

from dataclasses import dataclass, field
from typing import Literal
lazy from collections.abc import Mapping

type Operation = Literal["merge", "exact"]


@dataclass(frozen=True)
class MergePolicy:
    """Apply exact path overrides to live containers, leaving composition unchanged.

    Objects merge recursively. Arrays replace by default. An exact path owns
    its whole subtree only when the composed overlay sets that path.
    Each path element is a literal key, including any dots in the name.
    """

    arrays: Operation = "exact"
    paths: Mapping[tuple[str, ...], Operation] = field(default_factory=frozendict)


DEFAULT_POLICY = MergePolicy()
