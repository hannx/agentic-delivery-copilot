"""Trace sink that ships redacted events to Langfuse 5.x as observations.

Each run is one Langfuse trace whose ID is derived from the run ID, with one root span;
every event becomes a child observation. Observations are created after the fact, so
their timestamps are send time; true durations are in the metadata.
"""

from __future__ import annotations

from typing import Final, Literal, Protocol, overload

from langfuse.types import TraceContext

from delivery_copilot.domain.redaction import JsonLike
from delivery_copilot.domain.tracing import TraceEvent, TraceKind

OtherObservationType = Literal["tool", "guardrail", "span"]

OTHER_OBSERVATION_TYPES: Final[dict[TraceKind, OtherObservationType]] = {
    TraceKind.TOOL_CALL: "tool",
    TraceKind.HOOK_DECISION: "guardrail",
    TraceKind.REVISION: "span",
}

Level = Literal["DEBUG", "DEFAULT", "WARNING", "ERROR"]


class LangfuseObservation(Protocol):
    """The part of a Langfuse observation the sink uses."""

    @property
    def id(self) -> str:
        """The observation (span) ID."""
        ...

    def end(self) -> object:
        """End the observation."""
        ...


class LangfuseClient(Protocol):
    """The part of ``langfuse.Langfuse`` the sink uses.

    Like Langfuse's own overloads, only a generation takes a model, usage and cost.
    """

    def create_trace_id(self, *, seed: str | None = None) -> str:
        """Return a trace ID, deterministic for a given seed."""
        ...

    @overload
    def start_observation(  # mirrors the Langfuse API
        self,
        *,
        trace_context: TraceContext | None = None,
        name: str,
        as_type: Literal["generation"],
        input: JsonLike = None,  # Langfuse's keyword name
        output: JsonLike = None,
        metadata: JsonLike = None,
        level: Level | None = None,
        status_message: str | None = None,
        model: str | None = None,
        usage_details: dict[str, int] | None = None,
        cost_details: dict[str, float] | None = None,
    ) -> LangfuseObservation: ...

    @overload
    def start_observation(  # mirrors the Langfuse API
        self,
        *,
        trace_context: TraceContext | None = None,
        name: str,
        as_type: Literal["span"] = "span",
        input: JsonLike = None,  # Langfuse's keyword name
        output: JsonLike = None,
        metadata: JsonLike = None,
        level: Level | None = None,
        status_message: str | None = None,
    ) -> LangfuseObservation: ...

    @overload
    def start_observation(  # mirrors the Langfuse API
        self,
        *,
        trace_context: TraceContext | None = None,
        name: str,
        as_type: Literal["tool"],
        input: JsonLike = None,  # Langfuse's keyword name
        output: JsonLike = None,
        metadata: JsonLike = None,
        level: Level | None = None,
        status_message: str | None = None,
    ) -> LangfuseObservation: ...

    @overload
    def start_observation(  # mirrors the Langfuse API
        self,
        *,
        trace_context: TraceContext | None = None,
        name: str,
        as_type: Literal["guardrail"],
        input: JsonLike = None,  # Langfuse's keyword name
        output: JsonLike = None,
        metadata: JsonLike = None,
        level: Level | None = None,
        status_message: str | None = None,
    ) -> LangfuseObservation: ...

    def flush(self) -> None:
        """Send everything buffered."""
        ...

    def get_trace_url(self, *, trace_id: str | None = None) -> str | None:
        """Return the web URL of a trace."""
        ...


class LangfuseTraceSink:
    """Sends each redacted event as a Langfuse observation under the run's root span."""

    def __init__(self, client: LangfuseClient, run_id: str) -> None:
        """Open the run's root span on the trace ID seeded by ``run_id``."""
        self._client = client
        self.trace_id = client.create_trace_id(seed=run_id)
        self._root = client.start_observation(
            trace_context={"trace_id": self.trace_id},
            name=f"run {run_id}",
            as_type="span",
            metadata={"run_id": run_id},
        )
        self._root_open = True

    def send(self, event: TraceEvent) -> None:
        """Create and end one observation for ``event``.

        An agent call becomes a generation with model, usage and cost; a tool call a
        tool, a hook decision a guardrail and a revision a span.
        """
        trace_context: TraceContext = {
            "trace_id": self.trace_id,
            "parent_span_id": self._root.id,
        }
        metadata: JsonLike = {
            **event.metadata,
            "event_kind": event.kind.value,
            "event_role": event.role,
        }
        level: Level | None = "ERROR" if event.is_error else None
        if event.kind is TraceKind.AGENT_CALL:
            observation = self._client.start_observation(
                trace_context=trace_context,
                name=event.name,
                as_type="generation",
                input=event.input,
                output=event.output,
                metadata=metadata,
                level=level,
                status_message=event.error,
                model=event.model,
                usage_details=_usage_details(event),
                # Langfuse takes floats; the exact Decimal stays in the run's cost summary.
                cost_details=None if event.cost_usd is None else {"total": float(event.cost_usd)},
            )
        else:
            observation = self._client.start_observation(
                trace_context=trace_context,
                name=event.name,
                as_type=OTHER_OBSERVATION_TYPES[event.kind],
                input=event.input,
                output=event.output,
                metadata=metadata,
                level=level,
                status_message=event.error,
            )
        observation.end()

    def flush(self) -> None:
        """End the root span (once) and flush the client."""
        if self._root_open:
            self._root.end()
            self._root_open = False
        self._client.flush()

    def trace_url(self) -> str | None:
        """Return the web URL of this run's trace."""
        return self._client.get_trace_url(trace_id=self.trace_id)


def _usage_details(event: TraceEvent) -> dict[str, int] | None:
    """Return Langfuse usage details for ``event``'s token counts."""
    usage = event.usage
    if usage is None:
        return None
    return {
        "input": usage.input_tokens,
        "output": usage.output_tokens,
        "cache_creation_input_tokens": usage.cache_creation_input_tokens,
        "cache_read_input_tokens": usage.cache_read_input_tokens,
    }
