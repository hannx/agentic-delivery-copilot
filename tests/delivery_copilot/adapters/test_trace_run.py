"""RunTracer redacts every event before a sink sees it and sums cost from the events."""

from __future__ import annotations

import logging
from decimal import Decimal

import pytest

from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer
from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage
from delivery_copilot.ports.trace import TracePort

SECRET_VALUE = "literal-secret-value-42"  # noqa: S105  # fake test value


def _tracer() -> tuple[RunTracer, InMemoryTraceSink]:
    sink = InMemoryTraceSink()
    return RunTracer(sink, Redactor.from_name_pools(secrets=(SECRET_VALUE,))), sink


def test_is_a_trace_port() -> None:
    tracer, _ = _tracer()
    port: TracePort = tracer
    assert port is tracer


def test_every_string_field_is_redacted_before_the_sink() -> None:
    tracer, sink = _tracer()
    tracer.record(
        TraceEvent(
            kind=TraceKind.TOOL_CALL,
            name="lookup Ada",
            role="Larkspur",
            model="Brightmoor Foods",
            input={"who": "Ada Larkspur", "key": SECRET_VALUE},
            output=["mail ada.larkspur@example.com"],
            metadata={"phone": "+44 20 7946 0958", "turns": 3},
            error="failed for Ada",
        )
    )
    [event] = sink.events
    assert event == TraceEvent(
        kind=TraceKind.TOOL_CALL,
        name="lookup [PERSON]",
        role="[PERSON]",
        model="[COMPANY]",
        input={"who": "[PERSON]", "key": "[SECRET]"},
        output=["mail [EMAIL]"],
        metadata={"phone": "[PHONE]", "turns": 3},
        error="failed for [PERSON]",
    )


def test_cost_summary_comes_from_recorded_events() -> None:
    tracer, _ = _tracer()
    tracer.record(
        TraceEvent(
            kind=TraceKind.AGENT_CALL,
            name="a",
            usage=Usage(input_tokens=10, output_tokens=5),
            cost_usd=Decimal("0.25"),
        )
    )
    tracer.record(TraceEvent(kind=TraceKind.AGENT_CALL, name="b", is_error=True))
    summary = tracer.cost_summary()
    assert summary.calls == 2
    assert summary.cost_usd == Decimal("0.25")
    assert summary.usage == Usage(input_tokens=10, output_tokens=5)
    assert not summary.complete


def test_flush_reaches_the_sink() -> None:
    tracer, sink = _tracer()
    tracer.flush()
    tracer.flush()
    assert sink.flushes == 2


class BrokenSink(InMemoryTraceSink):
    """A sink whose backend is down."""

    def send(self, event: TraceEvent) -> None:
        """Fail like an unreachable backend."""
        raise ConnectionError("Ada at backend")

    def flush(self) -> None:
        """Fail like an unreachable backend."""
        raise ConnectionError("down")


def test_sink_failure_is_logged_not_raised_and_cost_still_counts(
    caplog: pytest.LogCaptureFixture,
) -> None:
    tracer = RunTracer(BrokenSink(), Redactor.from_name_pools())
    with caplog.at_level(logging.WARNING):
        tracer.record(TraceEvent(kind=TraceKind.AGENT_CALL, name="a", cost_usd=Decimal(1)))
        tracer.flush()
    assert tracer.cost_summary().cost_usd == Decimal(1)
    assert "ConnectionError" in caplog.text
    assert "Ada" not in caplog.text


def test_redaction_failure_is_logged_not_raised_and_keeps_only_numbers(
    caplog: pytest.LogCaptureFixture,
) -> None:
    tracer, sink = _tracer()
    loop: dict[str, object] = {"who": "Ada"}
    loop["self"] = loop
    event = TraceEvent(
        kind=TraceKind.AGENT_CALL,
        name="Ada",
        input=loop,  # type: ignore[arg-type]  # a self-referencing dict is not JsonLike
        usage=Usage(input_tokens=3),
        cost_usd=Decimal("0.5"),
        budget_usd=Decimal("0.7"),
    )
    with caplog.at_level(logging.WARNING):
        tracer.record(event)
    assert "RecursionError" in caplog.text
    assert sink.events == [
        TraceEvent(
            kind=TraceKind.AGENT_CALL,
            name="[redaction failed]",
            usage=Usage(input_tokens=3),
            cost_usd=Decimal("0.5"),
            budget_usd=Decimal("0.7"),
            error="[redaction failed]",
        )
    ]
    assert tracer.cost_summary().cost_usd == Decimal("0.5")


def test_the_export_gets_the_same_redacted_events_and_the_sink_stays_the_main_one() -> None:
    sink, export = InMemoryTraceSink(), InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools(), export=export)

    tracer.record(TraceEvent(kind=TraceKind.REVISION, name="claim_revision", input="Ada is late"))
    tracer.flush()

    assert tracer.sink is sink
    assert export.events == sink.events
    assert export.events[0].input == "[PERSON] is late"
    assert (sink.flushes, export.flushes) == (1, 1)


def test_a_failing_export_is_logged_and_neither_the_sink_nor_the_run_stops(
    caplog: pytest.LogCaptureFixture,
) -> None:
    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools(), export=BrokenSink())

    with caplog.at_level(logging.WARNING):
        tracer.record(TraceEvent(kind=TraceKind.AGENT_CALL, name="a", cost_usd=Decimal(1)))
        tracer.flush()

    assert len(sink.events) == 1
    assert sink.flushes == 1
    assert tracer.cost_summary().cost_usd == Decimal(1)
    assert "trace export failed to send an event: ConnectionError" in caplog.text
    assert "trace export failed to flush: ConnectionError" in caplog.text
    assert "Ada" not in caplog.text


def test_a_failing_sink_does_not_keep_the_event_from_the_export() -> None:
    export = InMemoryTraceSink()
    tracer = RunTracer(BrokenSink(), Redactor.from_name_pools(), export=export)

    tracer.record(TraceEvent(kind=TraceKind.AGENT_CALL, name="a"))
    tracer.flush()

    assert len(export.events) == 1
    assert export.flushes == 1
