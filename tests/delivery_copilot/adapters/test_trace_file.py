"""The local JSON export of a run's redacted trace, and reading it back (Story 7.5)."""

from __future__ import annotations

import json
import os
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_copilot.adapters.trace_file import (
    TRACE_FILE_SUFFIX,
    JsonTraceFileSink,
    TraceExport,
    read_trace_file,
    trace_file_path,
)
from delivery_copilot.domain.errors import TraceFileError
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage

RUN_ID = "05-20261207T090000Z"
CALL = TraceEvent(
    kind=TraceKind.AGENT_CALL,
    name="risk_analyst",
    role="risk_analyst",
    model="a-model",
    input={"user_prompt": "Week 5."},
    output={"raid_entries": [{"text": "[PERSON] is late"}]},
    metadata={"turns": 3, "locations": ("a", "b")},
    usage=Usage(input_tokens=1000, output_tokens=200),
    cost_usd=Decimal("0.05"),
    budget_usd=Decimal("1.00"),
)
REVISION = TraceEvent(
    kind=TraceKind.REVISION,
    name="claim_revision",
    role="risk_analyst",
    is_error=True,
    error="the call failed",
)


def test_events_are_written_on_flush_only(tmp_path: Path) -> None:
    sink = JsonTraceFileSink(tmp_path / "traces", RUN_ID, trace_id="abc123")
    sink.send(CALL)

    assert not (tmp_path / "traces").exists()
    sink.flush()

    path = tmp_path / "traces" / f"{RUN_ID}{TRACE_FILE_SUFFIX}"
    assert path == trace_file_path(tmp_path / "traces", RUN_ID)
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["run_id"] == RUN_ID
    assert data["langfuse_trace_id"] == "abc123"
    [event] = data["events"]
    assert event["cost_usd"] == "0.05"  # exact, never a float
    assert event["usage"]["input_tokens"] == 1000
    assert list(tmp_path.joinpath("traces").iterdir()) == [path]  # no temporary file left


def test_a_written_file_reads_back_as_the_same_events(tmp_path: Path) -> None:
    sink = JsonTraceFileSink(tmp_path, RUN_ID, trace_id=None)
    sink.send(CALL)
    sink.send(REVISION)
    sink.flush()

    export = read_trace_file(trace_file_path(tmp_path, RUN_ID))

    assert export == TraceExport(
        run_id=RUN_ID,
        trace_id=None,
        # Tuples come back as lists: JSON has only arrays.
        events=(
            TraceEvent(**{**CALL.__dict__, "metadata": {"turns": 3, "locations": ["a", "b"]}}),
            REVISION,
        ),
    )


def test_a_second_flush_rewrites_the_file_with_every_event(tmp_path: Path) -> None:
    sink = JsonTraceFileSink(tmp_path, RUN_ID)
    sink.send(CALL)
    sink.flush()
    sink.send(REVISION)
    sink.flush()

    assert len(read_trace_file(trace_file_path(tmp_path, RUN_ID)).events) == 2


def test_a_value_json_cannot_hold_is_written_as_text(tmp_path: Path) -> None:
    sink = JsonTraceFileSink(tmp_path, RUN_ID)
    sink.send(TraceEvent(kind=TraceKind.TOOL_CALL, name="t", output={"amount": Decimal("1.5")}))
    sink.flush()

    [event] = read_trace_file(trace_file_path(tmp_path, RUN_ID)).events
    assert event.output == {"amount": "1.5"}


@pytest.mark.parametrize(
    ("content", "reason"),
    [
        ("not json", "not JSON"),
        ('{"run_id": "x"}', "not a trace export"),
        (
            '{"format": "delivery-copilot-trace", "version": 1, "run_id": "x",'
            ' "langfuse_trace_id": null, "events": [{"kind": "nope", "name": "x"}]}',
            "not a trace export",
        ),
    ],
)
def test_an_invalid_file_raises_a_trace_file_error(
    tmp_path: Path, content: str, reason: str
) -> None:
    path = tmp_path / "bad.trace.json"
    path.write_text(content, encoding="utf-8")

    with pytest.raises(TraceFileError, match=reason):
        read_trace_file(path)


def test_a_missing_file_raises_a_trace_file_error(tmp_path: Path) -> None:
    with pytest.raises(TraceFileError, match="cannot be read"):
        read_trace_file(tmp_path / "missing.trace.json")


def test_a_failed_write_leaves_no_partial_file_and_raises(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refuse(source: object, target: object) -> None:
        raise PermissionError("refused")

    monkeypatch.setattr(os, "replace", refuse)
    sink = JsonTraceFileSink(tmp_path, RUN_ID)
    sink.send(CALL)

    with pytest.raises(PermissionError):
        sink.flush()

    assert list(tmp_path.iterdir()) == []
