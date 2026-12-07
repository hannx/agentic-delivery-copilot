"""The fake-model gate revision run and the finder on its export (Story 7.5); no key, no network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest
from find_gate_revision import main as find_main
from gate_revision_trace import main as trace_main

from delivery_copilot.adapters.trace_file import TRACE_FILE_SUFFIX


def _export(folder: Path) -> Path:
    [path] = folder.glob(f"*{TRACE_FILE_SUFFIX}")
    return path


def test_the_fake_run_writes_a_trace_with_a_fail_revise_pass_sequence(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code = trace_main(["--out", str(tmp_path / "traces"), "--runs-dir", str(tmp_path / "runs")])

    out = capsys.readouterr().out
    assert code == 0
    path = _export(tmp_path / "traces")
    assert f"Trace export: {path}" in out
    assert "no Langfuse trace ID" in out
    assert "Gate revision 1 of 1: risk_analyst (risk), attempt 2: passed" in out
    assert "agent_call risk_analyst: the call whose Claims failed" in out
    assert "claim_revision: sent back raid_entries[0].description (failed: citations_exist)" in out
    assert "agent_call risk_analyst: the revision call" in out
    assert "claim_recheck: passed raid_entries[0].description" in out
    data = json.loads(path.read_text(encoding="utf-8"))
    [revision] = [e for e in data["events"] if e["name"] == "claim_revision"]
    [claim] = revision["input"]["claims"]
    assert claim["failed_checks"][0]["check"] == "citations_exist"
    assert "INT-999" in claim["failed_checks"][0]["detail"]

    # The finder prints the same sequence from the file alone.
    assert find_main([str(path)]) == 0
    assert "attempt 2: passed" in capsys.readouterr().out


def test_the_finder_says_when_a_trace_has_no_gate_revision(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / f"run-1{TRACE_FILE_SUFFIX}"
    path.write_text(
        json.dumps(
            {
                "format": "delivery-copilot-trace",
                "version": 1,
                "run_id": "run-1",
                "langfuse_trace_id": "abc123",
                "events": [{"kind": "agent_call", "name": "risk_analyst"}],
            }
        ),
        encoding="utf-8",
    )

    assert find_main([str(path)]) == 1
    out = capsys.readouterr().out
    assert "Langfuse trace ID abc123" in out
    assert "No gate revision in this trace." in out


def test_the_finder_refuses_an_invalid_file_with_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "bad.trace.json"
    path.write_text("{", encoding="utf-8")

    assert find_main([str(path)]) == 2
    assert "is not JSON" in capsys.readouterr().err
