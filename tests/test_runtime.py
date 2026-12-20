"""Exercise the shared Modify script stream contract."""

import sys
from io import StringIO

import pytest
from chezmoi_modify.line_kv import merge_managed_keys
from chezmoi_modify.runtime import run_modify


def test_run_modify_keeps_diagnostics_out_of_target_text(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("CHEZMOI_SOURCE_FILE", "modify_private_dot_npmrc")
    monkeypatch.setattr(sys, "stdin", StringIO("local=1"))
    run_modify(lambda live, _script: merge_managed_keys(live, ""))
    captured = capsys.readouterr()
    assert captured.out == "local=1\n"
    assert captured.err == "warning: managed key/value overlay is empty\n"


def test_run_modify_requires_a_script_path(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("CHEZMOI_SOURCE_FILE", raising=False)
    with pytest.raises(SystemExit, match="CHEZMOI_SOURCE_FILE is not set"):
        run_modify(merge_managed_keys)
