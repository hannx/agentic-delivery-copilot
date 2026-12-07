"""The Langfuse sink ships events as observations under one root span per run."""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any

from delivery_copilot.adapters.trace_langfuse import LangfuseTraceSink
from delivery_copilot.domain.redaction import JsonLike
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage


@dataclass
class FakeObservation:
    """Records whether it was ended."""

    id: str
    kwargs: dict[str, Any]
    ended: int = 0

    def end(self) -> FakeObservation:
        """Mark ended."""
        self.ended += 1
        return self


@dataclass
class FakeLangfuse:
    """Stands in for ``langfuse.Langfuse``; no network."""

    observations: list[FakeObservation] = field(default_factory=list)
    seeds: list[str | None] = field(default_factory=list)
    flushes: int = 0

    def create_trace_id(self, *, seed: str | None = None) -> str:
        """Return a trace ID derived from ``seed``."""
        self.seeds.append(seed)
        return f"trace-{seed}"

    # Any: mirrors the many optional keyword arguments of the real client.
    def start_observation(self, **kwargs: Any) -> FakeObservation:
        """Record the observation."""
        observation = FakeObservation(id=f"obs-{len(self.observations)}", kwargs=kwargs)
        self.observations.append(observation)
        return observation

    def flush(self) -> None:
        """Count flushes."""
        self.flushes += 1

    def get_trace_url(self, *, trace_id: str | None = None) -> str | None:
        """Return a fake URL."""
        return f"https://langfuse.invalid/trace/{trace_id}"


def _sink() -> tuple[LangfuseTraceSink, FakeLangfuse]:
    client = FakeLangfuse()
    return LangfuseTraceSink(client, run_id="run-7"), client


def test_root_span_is_on_the_seeded_trace_id() -> None:
    sink, client = _sink()
    assert client.seeds == ["run-7"]
    [root] = client.observations
    assert root.kwargs["trace_context"] == {"trace_id": "trace-run-7"}
    assert root.kwargs["as_type"] == "span"
    assert root.kwargs["name"] == "run run-7"
    assert sink.trace_id == "trace-run-7"
    assert sink.trace_url() == "https://langfuse.invalid/trace/trace-run-7"


def test_agent_call_becomes_an_ended_generation_with_usage_and_cost() -> None:
    sink, client = _sink()
    sink.send(
        TraceEvent(
            kind=TraceKind.AGENT_CALL,
            name="risk_analyst",
            role="risk_analyst",
            model="claude-sonnet-5-5",
            input={"user_prompt": "p"},
            output={"a": 1},
            metadata={"num_turns": 2},
            usage=Usage(
                input_tokens=10,
                output_tokens=4,
                cache_creation_input_tokens=2,
                cache_read_input_tokens=1,
            ),
            cost_usd=Decimal("0.0125"),
        )
    )
    observation = client.observations[1]
    assert observation.ended == 1
    assert observation.kwargs == {
        "trace_context": {"trace_id": "trace-run-7", "parent_span_id": "obs-0"},
        "name": "risk_analyst",
        "as_type": "generation",
        "input": {"user_prompt": "p"},
        "output": {"a": 1},
        "metadata": {"num_turns": 2, "event_kind": "agent_call", "event_role": "risk_analyst"},
        "level": None,
        "status_message": None,
        "model": "claude-sonnet-5-5",
        "usage_details": {
            "input": 10,
            "output": 4,
            "cache_creation_input_tokens": 2,
            "cache_read_input_tokens": 1,
        },
        "cost_details": {"total": 0.0125},
    }


def test_kinds_map_to_observation_types_and_errors_to_level() -> None:
    sink, client = _sink()
    for kind in (TraceKind.TOOL_CALL, TraceKind.HOOK_DECISION, TraceKind.REVISION):
        sink.send(TraceEvent(kind=kind, name=kind.value, is_error=True, error="boom"))
    types = [o.kwargs["as_type"] for o in client.observations[1:]]
    assert types == ["tool", "guardrail", "span"]
    for observation in client.observations[1:]:
        assert observation.kwargs["level"] == "ERROR"
        assert observation.kwargs["status_message"] == "boom"
        assert "usage_details" not in observation.kwargs
        assert "cost_details" not in observation.kwargs
        assert "model" not in observation.kwargs


def test_flush_ends_root_once_and_flushes_client() -> None:
    sink, client = _sink()
    sink.flush()
    sink.flush()
    assert client.observations[0].ended == 1
    assert client.flushes == 2


def test_agent_call_without_usage_or_cost_sends_none() -> None:
    sink, client = _sink()
    sink.send(TraceEvent(kind=TraceKind.AGENT_CALL, name="a", is_error=True, error="no result"))
    kwargs = client.observations[1].kwargs
    assert kwargs["usage_details"] is None
    assert kwargs["cost_details"] is None
    assert kwargs["level"] == "ERROR"


def test_caller_metadata_keys_are_not_overwritten() -> None:
    sink, client = _sink()
    sink.send(
        TraceEvent(
            kind=TraceKind.HOOK_DECISION,
            name="allow_list",
            role="risk_analyst",
            metadata={"kind": "block", "role": "tool owner"},
        )
    )
    assert client.observations[1].kwargs["metadata"] == {
        "kind": "block",
        "role": "tool owner",
        "event_kind": "hook_decision",
        "event_role": "risk_analyst",
    }


def test_the_gate_spans_carry_what_failed_and_what_the_recheck_found() -> None:
    sink, client = _sink()
    failing: JsonLike = {"claims": [{"location": "raid_entries[0].description", "text": "Blocked"}]}
    found: JsonLike = {"still_failing": []}
    sink.send(TraceEvent(kind=TraceKind.REVISION, name="claim_revision", input=failing))
    sink.send(TraceEvent(kind=TraceKind.REVISION, name="claim_recheck", output=found))

    _, revision, recheck = client.observations
    assert (revision.kwargs["name"], revision.kwargs["as_type"]) == ("claim_revision", "span")
    assert revision.kwargs["input"] == failing
    assert (recheck.kwargs["name"], recheck.kwargs["as_type"]) == ("claim_recheck", "span")
    assert recheck.kwargs["output"] == found
