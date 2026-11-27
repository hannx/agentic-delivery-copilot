"""TracePort: where every agent call, tool call, hook decision and revision is recorded."""

from __future__ import annotations

from typing import Protocol

from delivery_copilot.domain.tracing import RunCost, TraceEvent


class TracePort(Protocol):
    """Records trace events for one run and sums their cost.

    Implementations redact every event before it leaves the process (FR-43, NFR-6).
    ``record`` and ``flush`` must not raise: tracing never stops a run (NFR-4).
    """

    def record(self, event: TraceEvent) -> None:
        """Record one event."""
        ...

    def cost_summary(self) -> RunCost:
        """Return tokens and cost summed from the events recorded so far."""
        ...

    def flush(self) -> None:
        """Send everything recorded so far to the trace backend."""
        ...
