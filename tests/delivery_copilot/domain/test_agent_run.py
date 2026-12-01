"""What happened to each agent step of a run, and the budget line (FR-44, FR-47)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.domain.agent_run import (
    STATUS_TEXTS,
    AgentPartResult,
    AgentPartStatus,
    AgentRunSummary,
    format_budget_line,
)
from delivery_copilot.domain.tracing import RunCost, Usage


def _cost(calls: int = 2, without: int = 0, cost: str = "1.2") -> RunCost:
    return RunCost(
        calls=calls,
        calls_without_cost=without,
        usage=Usage(input_tokens=200, output_tokens=100, cache_read_input_tokens=5),
        cost_usd=Decimal(cost),
    )


def _part(part: str, status: AgentPartStatus) -> AgentPartResult:
    return AgentPartResult(part=part, role=AgentRole.RISK_ANALYST, status=status)


def test_every_status_has_a_dry_text() -> None:
    assert set(STATUS_TEXTS) == set(AgentPartStatus)
    assert STATUS_TEXTS[AgentPartStatus.NOT_RUN] == "Not run: the run's spend cap was reached"
    assert (
        _part("risk", AgentPartStatus.TURN_LIMIT).status_text
        == STATUS_TEXTS[AgentPartStatus.TURN_LIMIT]
    )


def test_incomplete_parts_are_every_part_not_completed_in_order() -> None:
    summary = AgentRunSummary(
        max_budget_usd=Decimal(1),
        cost=_cost(),
        parts=(
            _part("risk", AgentPartStatus.COMPLETED),
            _part("finance", AgentPartStatus.FAILED),
            _part("scope", AgentPartStatus.NOT_RUN),
        ),
    )
    assert [part.part for part in summary.incomplete_parts] == ["finance", "scope"]


def test_budget_line_shows_cap_cost_calls_and_tokens_rounded_at_presentation() -> None:
    summary = AgentRunSummary(max_budget_usd=Decimal(1), cost=_cost(cost="1.200049"), parts=())
    assert format_budget_line(summary) == (
        "Spend cap USD 1.0000; spent USD 1.2000 in 2 agent calls;"
        " tokens: 200 input, 100 output, 305 total"
    )


def test_budget_line_says_when_cost_is_incomplete() -> None:
    summary = AgentRunSummary(max_budget_usd=Decimal(5), cost=_cost(calls=3, without=1), parts=())
    assert format_budget_line(summary) == (
        "Spend cap USD 5.0000; cost not complete: 1 of 3 agent calls reported no cost;"
        " tokens: 200 input, 100 output, 305 total"
    )


@pytest.mark.parametrize(("calls", "word"), [(1, "agent call"), (0, "agent calls")])
def test_budget_line_counts_calls_in_words(calls: int, word: str) -> None:
    summary = AgentRunSummary(max_budget_usd=Decimal(5), cost=_cost(calls=calls), parts=())
    assert f"in {calls} {word};" in format_budget_line(summary)


def test_a_timed_out_step_has_its_own_status_text() -> None:
    assert STATUS_TEXTS[AgentPartStatus.TIMED_OUT] == "Stopped: the call timed out"


def test_a_call_stopped_at_the_cap_reached_its_share_of_it() -> None:
    assert STATUS_TEXTS[AgentPartStatus.STOPPED_AT_CAP] == (
        "Stopped: the call reached its share of the run's spend cap"
    )
