"""Helpers that several test modules share."""

import importlib.machinery
import importlib.util
import os
from pathlib import Path
from types import ModuleType
from typing import NoReturn

import pytest

REPO = Path(__file__).resolve().parent.parent
BIN_DIR = REPO / "managed" / "dot_local" / "bin"


def load_script(name: str) -> ModuleType:
    """Import the extensionless Python script that chezmoi installs as ~/.local/bin/<name>."""
    loader = importlib.machinery.SourceFileLoader(
        name.replace("-", "_"), str(BIN_DIR / f"executable_{name}")
    )
    spec = importlib.machinery.ModuleSpec(loader.name, loader, origin=loader.path)
    spec.has_location = True
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def skip_unless_ci(reason: str) -> NoReturn:
    """Skip a test whose tool or capability is missing locally, but fail it in CI.

    CI installs every tool the suite drives, so a missing one there is a setup defect that would
    otherwise hide a whole group of tests behind a skip.
    """
    if os.environ.get("CI", ""):
        pytest.fail(reason)
    pytest.skip(reason)
