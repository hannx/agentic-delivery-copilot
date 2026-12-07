"""The one TracePort implementation: redact, keep for the cost sum, forward to a sink.

Sinks only ever receive events that :class:`RunTracer` has already redacted, so a new sink
cannot forget redaction (FR-43, NFR-6). Cost is summed from the recorded events (FR-54). An
optional export sink (the local JSON file, Story 7.5) gets the same events; ``sink`` stays the
main one (Langfuse or memory), and a failure of either never reaches the other or the run.
"""

from __future__ import annotations

import dataclasses
import logging
from typing import Final, Protocol

from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.domain.tracing import RunCost, TraceEvent, summarize_cost

logger = logging.getLogger(__name__)

REDACTION_FAILED: Final = "[redaction failed]"
"""Name and error of an event whose text could not be redacted and was dropped."""


class TraceSink(Protocol):
    """Ships already-redacted trace events to a backend."""

    def send(self, event: TraceEvent) -> None:
        """Ship one redacted event."""
        ...

    def flush(self) -> None:
        """Push out anything buffered."""
        ...


class InMemoryTraceSink:
    """Keeps events in memory; used in tests and when Langfuse is not configured."""

    def __init__(self) -> None:
        """Start empty."""
        self.events: list[TraceEvent] = []
        self.flushes = 0

    def send(self, event: TraceEvent) -> None:
        """Keep ``event``."""
        self.events.append(event)

    def flush(self) -> None:
        """Count the flush; nothing is buffered."""
        self.flushes += 1


def _redact_optional(redactor: Redactor, text: str | None) -> str | None:
    return None if text is None else redactor.redact(text)


class RunTracer:
    """Redacts every event, keeps it for the run's cost summary and forwards it to a sink."""

    def __init__(
        self, sink: TraceSink, redactor: Redactor, export: TraceSink | None = None
    ) -> None:
        """Trace one run into ``sink`` and ``export`` (if any), redacting with ``redactor``."""
        self.sink = sink
        self.export = export
        self.redactor = redactor
        self._events: list[TraceEvent] = []

    def _sinks(self) -> tuple[tuple[str, TraceSink], ...]:
        main = (("trace sink", self.sink),)
        return main if self.export is None else (*main, ("trace export", self.export))

    def record(self, event: TraceEvent) -> None:
        """Redact ``event``, keep it and send it; never raises.

        If redaction fails, only the event's kind, usage, cost, budget and error flag are kept, so
        the cost summary stays right and no unredacted text leaves. Failures are logged by
        error type only: a message could echo unredacted text.
        """
        try:
            redacted = self._redact(event)
        except Exception as error:  # tracing must never stop a run (NFR-4)
            logger.warning("trace event redaction failed: %s", type(error).__name__)
            redacted = TraceEvent(
                kind=event.kind,
                name=REDACTION_FAILED,
                usage=event.usage,
                cost_usd=event.cost_usd,
                budget_usd=event.budget_usd,
                is_error=event.is_error,
                error=REDACTION_FAILED,
            )
        self._events.append(redacted)
        for label, sink in self._sinks():
            try:
                sink.send(redacted)
            except Exception as error:  # tracing must never stop a run (NFR-4)
                logger.warning("%s failed to send an event: %s", label, type(error).__name__)

    def _redact(self, event: TraceEvent) -> TraceEvent:
        redactor = self.redactor
        return dataclasses.replace(
            event,
            name=redactor.redact(event.name),
            role=_redact_optional(redactor, event.role),
            model=_redact_optional(redactor, event.model),
            input=redactor.redact_value(event.input),
            output=redactor.redact_value(event.output),
            metadata={
                redactor.redact(key): redactor.redact_value(value)
                for key, value in event.metadata.items()
            },
            error=_redact_optional(redactor, event.error),
        )

    def cost_summary(self) -> RunCost:
        """Return tokens and cost summed from the recorded events."""
        return summarize_cost(self._events)

    def flush(self) -> None:
        """Flush the sink and the export; a failure is logged, not raised."""
        for label, sink in self._sinks():
            try:
                sink.flush()
            except Exception as error:  # tracing must never stop a run (NFR-4)
                logger.warning("%s failed to flush: %s", label, type(error).__name__)
