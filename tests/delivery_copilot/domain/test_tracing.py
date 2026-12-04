"""Run cost is summed by code from trace events only (FR-54, epic 3 run envelope)."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal

import pytest

from delivery_copilot.domain.tracing import (
    SMALL_CALL_BUDGET_USD,
    RunCost,
    TraceEvent,
    TraceKind,
    Usage,
    summarize_cost,
)


def _call(cost: str | None, usage: Usage | None = None, *, is_error: bool = False) -> TraceEvent:
    return TraceEvent(
        kind=TraceKind.AGENT_CALL,
        name="risk_analyst",
        usage=usage,
        cost_usd=None if cost is None else Decimal(cost),
        is_error=is_error,
    )


def test_kinds_cover_calls_tools_hooks_and_revisions() -> None:
    assert {kind.value for kind in TraceKind} == {
        "agent_call",
        "tool_call",
        "hook_decision",
        "revision",
    }


def test_empty_run_costs_nothing_and_is_not_complete() -> None:
    summary = summarize_cost([])
    assert summary == RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
    # No agent call (e.g. a replayed run): nothing was costed, so it is not complete.
    assert not summary.complete


@pytest.mark.parametrize(
    ("budget", "cost", "unknown"), [("0.05", "0.15", 0), ("0.06", "0.10", 1), (None, "0.10", 1)]
)
def test_only_a_small_call_without_cost_is_counted_at_its_budget(
    budget: str | None, cost: str, unknown: int
) -> None:
    silent = replace(_call(None), budget_usd=None if budget is None else Decimal(budget))

    summary = summarize_cost([_call("0.10"), silent])

    assert Decimal("0.05") == SMALL_CALL_BUDGET_USD
    assert (summary.calls, summary.cost_usd, summary.calls_without_cost) == (
        2,
        Decimal(cost),
        unknown,
    )


def test_tokens_and_cost_are_summed_exactly() -> None:
    events = [
        _call("0.10", Usage(input_tokens=100, output_tokens=20, cache_read_input_tokens=5)),
        _call("0.20", Usage(input_tokens=1, output_tokens=2, cache_creation_input_tokens=3)),
        _call("0.0003", None, is_error=True),
    ]
    summary = summarize_cost(events)
    assert summary.calls == 3
    assert summary.cost_usd == Decimal("0.3003")
    assert summary.usage == Usage(
        input_tokens=101,
        output_tokens=22,
        cache_creation_input_tokens=3,
        cache_read_input_tokens=5,
    )
    assert summary.usage.total_tokens == 131
    assert summary.complete


def test_call_without_cost_marks_summary_incomplete() -> None:
    summary = summarize_cost([_call("0.10"), _call(None)])
    assert summary.calls == 2
    assert summary.calls_without_cost == 1
    assert summary.cost_usd == Decimal("0.10")
    assert not summary.complete


def test_only_agent_calls_are_counted() -> None:
    others = [
        TraceEvent(kind=kind, name="x", cost_usd=Decimal(1), usage=Usage(input_tokens=9))
        for kind in (TraceKind.TOOL_CALL, TraceKind.HOOK_DECISION, TraceKind.REVISION)
    ]
    summary = summarize_cost([*others, _call("0.5")])
    assert summary.calls == 1
    assert summary.cost_usd == Decimal("0.5")
    assert summary.usage == Usage()


def test_usage_from_sdk_mapping_ignores_unknown_and_bad_values() -> None:
    usage = Usage.from_mapping(
        {
            "input_tokens": 10,
            "output_tokens": 4,
            "cache_read_input_tokens": 2,
            "cache_creation_input_tokens": True,
            "server_tool_use": {"web_search_requests": 0},
            "service_tier": "standard",
        }
    )
    assert usage == Usage(input_tokens=10, output_tokens=4, cache_read_input_tokens=2)
    assert Usage.from_mapping(None) is None


def test_usage_rejects_negative_tokens() -> None:
    with pytest.raises(ValueError, match="input_tokens"):
        Usage(input_tokens=-1)


def test_event_defaults() -> None:
    event = TraceEvent(kind=TraceKind.REVISION, name="claim")
    assert event.metadata == {}
    assert event.input is None
    assert event.output is None
    assert not event.is_error
