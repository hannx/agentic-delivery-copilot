"""Trace events and the run cost summed from them (FR-54, NFR-6).

Every agent call, tool call, hook decision and revision is one :class:`TraceEvent`.
Tokens and cost are summed by :func:`summarize_cost` from ``agent_call`` events only: the
cost of a run is the SDK-reported cost of each call, summed by code. A call that reported no
cost is counted, so the summary can say it is incomplete. The one exception is a call whose own
budget was at most :data:`SMALL_CALL_BUDGET_USD`: it is taken to have cost that budget, so a
cent-sized call that timed out does not make the whole run's spend unknown.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from decimal import Decimal
from enum import StrEnum
from typing import Final

from delivery_copilot.domain.redaction import JsonLike

SMALL_CALL_BUDGET_USD: Final = Decimal("0.05")
"""Budget in US dollars up to which a call that reported no cost is counted at its budget."""


class TraceKind(StrEnum):
    """What a trace event records."""

    AGENT_CALL = "agent_call"
    TOOL_CALL = "tool_call"
    HOOK_DECISION = "hook_decision"
    REVISION = "revision"


@dataclass(frozen=True)
class Usage:
    """Token counts of one or more model calls, as the Agent SDK reports them."""

    input_tokens: int = 0
    output_tokens: int = 0
    cache_creation_input_tokens: int = 0
    cache_read_input_tokens: int = 0

    def __post_init__(self) -> None:
        """Reject negative counts."""
        for item in fields(self):
            if getattr(self, item.name) < 0:
                raise ValueError(f"{item.name} must not be negative")

    @property
    def total_tokens(self) -> int:
        """All tokens, cached or not."""
        return sum(getattr(self, item.name) for item in fields(self))

    def __add__(self, other: Usage) -> Usage:
        """Return the field-wise sum."""
        return Usage(
            **{
                item.name: getattr(self, item.name) + getattr(other, item.name)
                for item in fields(self)
            }
        )

    @classmethod
    def from_mapping(cls, usage: Mapping[str, object] | None) -> Usage | None:
        """Read the SDK's usage dict; unknown keys and non-integer values are ignored."""
        if usage is None:
            return None
        counts = {
            item.name: value
            for item in fields(cls)
            if isinstance(value := usage.get(item.name), int) and not isinstance(value, bool)
        }
        return cls(**counts)


@dataclass(frozen=True)
class TraceEvent:
    """One traced step of a run.

    Attributes:
        kind: What the event records.
        name: Short name, e.g. the agent role or the tool name.
        role: The agent role, if any.
        model: The model, for agent calls.
        input: What went in (prompts, tool arguments).
        output: What came out (structured output, tool result).
        metadata: Extra fields, e.g. durations, turns, session ID.
        usage: Token counts, for agent calls that reported them.
        cost_usd: Cost in US dollars, for agent calls that reported it.
        budget_usd: The call's own budget in US dollars, for agent calls that had one.
        is_error: Whether the step failed.
        error: Short description of the failure.
    """

    kind: TraceKind
    name: str
    role: str | None = None
    model: str | None = None
    input: JsonLike = None
    output: JsonLike = None
    metadata: Mapping[str, JsonLike] = field(default_factory=dict)
    usage: Usage | None = None
    cost_usd: Decimal | None = None
    budget_usd: Decimal | None = None
    is_error: bool = False
    error: str | None = None


@dataclass(frozen=True)
class RunCost:
    """Tokens and cost of a run's agent calls, summed from trace events.

    Attributes:
        calls: Number of agent calls.
        calls_without_cost: Agent calls that reported no cost and had no small budget.
        usage: Summed token counts.
        cost_usd: Summed cost in US dollars, unrounded.
    """

    calls: int
    calls_without_cost: int
    usage: Usage
    cost_usd: Decimal

    @property
    def complete(self) -> bool:
        """Whether there was at least one agent call and every one reported its cost."""
        return self.calls > 0 and self.calls_without_cost == 0


def summarize_cost(events: Iterable[TraceEvent]) -> RunCost:
    """Sum tokens and cost over the ``agent_call`` events in ``events``."""
    calls = 0
    without_cost = 0
    usage = Usage()
    cost = Decimal(0)
    for event in events:
        if event.kind is not TraceKind.AGENT_CALL:
            continue
        calls += 1
        if event.usage is not None:
            usage += event.usage
        if event.cost_usd is not None:
            cost += event.cost_usd
        elif event.budget_usd is not None and event.budget_usd <= SMALL_CALL_BUDGET_USD:
            cost += event.budget_usd
        else:
            without_cost += 1
    return RunCost(calls=calls, calls_without_cost=without_cost, usage=usage, cost_usd=cost)
