"""EVM and Earned Schedule formulas on hand-checked values.

The figures are the hand-checked week (``finance_week_hand_checked.json``, week 3): PV, EV,
AC and EAC per scope, and each scope's Planned Value per week. Every expected value was
worked out by hand (as fractions where a quotient does not terminate); none came from the code.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import ROUND_HALF_UP, Decimal

import pytest

from delivery_contracts.finance import PlannedValueEntry
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.evm import (
    actual_time,
    completion_week,
    cost_performance_index,
    cost_variance,
    cumulative_planned_value,
    earned_schedule,
    estimate_to_complete,
    is_behind_schedule,
    schedule_performance_index,
    schedule_variance,
    schedule_variance_time,
    spi_time,
    week_of,
)

RATIO = Decimal("0.0001")


def _ratio(value: Decimal) -> Decimal:
    return value.quantize(RATIO, rounding=ROUND_HALF_UP)


def _pv(work_item_id: str, week: int, value: str) -> PlannedValueEntry:
    return PlannedValueEntry(work_item_id=work_item_id, week=week, planned_value=Decimal(value))


PLAN = (
    _pv("A-1", 1, "1000"),
    _pv("A-1", 2, "1000"),
    _pv("A-2", 2, "1200"),
    _pv("A-2", 3, "1200"),
    _pv("A-3", 3, "800"),
    _pv("A-3", 4, "800"),
    _pv("B-1", 3, "1600"),
    _pv("B-1", 4, "1600"),
    _pv("B-2", 3, "0"),
)
WS_A = frozenset({"A-1", "A-2", "A-3"})
WS_B = frozenset({"B-1", "B-2"})
PROGRAM = WS_A | WS_B


# --- cost and money schedule figures ---


def test_cost_variance_is_earned_value_minus_actual_cost() -> None:
    assert cost_variance(Decimal(2000), Decimal(6760)) == Decimal(-4760)


def test_schedule_variance_is_earned_value_minus_planned_value() -> None:
    assert schedule_variance(Decimal(2000), Decimal(6800)) == Decimal(-4800)


def test_cpi_is_earned_value_over_actual_cost_unrounded() -> None:
    cpi = cost_performance_index(Decimal(2000), Decimal(6760))
    assert cpi == Decimal(2000) / Decimal(6760)
    assert cpi is not None
    assert _ratio(cpi) == Decimal("0.2959")


@pytest.mark.parametrize(("earned", "cost"), [("0", "1600"), ("2000", "0"), ("0", "0")])
def test_cpi_is_undefined_without_earned_value_or_actual_cost(earned: str, cost: str) -> None:
    assert cost_performance_index(Decimal(earned), Decimal(cost)) is None


def test_spi_is_earned_value_over_planned_value() -> None:
    spi = schedule_performance_index(Decimal(2000), Decimal(6800))
    assert spi is not None
    assert _ratio(spi) == Decimal("0.2941")
    assert schedule_performance_index(Decimal(0), Decimal(1600)) == Decimal(0)


def test_spi_is_undefined_without_planned_value() -> None:
    assert schedule_performance_index(Decimal(500), Decimal(0)) is None


def test_etc_is_eac_minus_actual_cost() -> None:
    assert estimate_to_complete(Decimal(31096), Decimal(6760)) == Decimal(24336)


def test_etc_is_undefined_without_eac() -> None:
    assert estimate_to_complete(None, Decimal(1600)) is None


# --- Earned Schedule (Lipke) ---


def test_cumulative_planned_value_runs_from_week_zero_to_the_last_planned_week() -> None:
    assert cumulative_planned_value(PLAN, WS_A) == (
        Decimal(0),
        Decimal(1000),
        Decimal(3200),
        Decimal(5200),
        Decimal(6000),
    )
    assert cumulative_planned_value(PLAN, WS_B) == (
        Decimal(0),
        Decimal(0),
        Decimal(0),
        Decimal(1600),
        Decimal(3200),
    )


def test_cumulative_planned_value_of_a_scope_without_a_plan_is_week_zero_only() -> None:
    assert cumulative_planned_value(PLAN, {"C-1"}) == (Decimal(0),)


def test_earned_schedule_interpolates_within_the_week_earned_value_reaches() -> None:
    # Program: C = (0, 1000, 3200, 6800, 9200); EV 2000 lies in week 2: 1 + 1000 / 2200.
    es = earned_schedule(cumulative_planned_value(PLAN, PROGRAM), Decimal(2000))
    assert es == 1 + Decimal(1000) / Decimal(2200)
    assert es is not None
    assert _ratio(es) == Decimal("1.4545")


def test_earned_schedule_takes_the_last_week_still_covered_when_earned_value_is_zero() -> None:
    # WS-B: weeks 1 and 2 plan nothing, so EV 0 covers them: ES = 2.
    assert earned_schedule(cumulative_planned_value(PLAN, WS_B), Decimal(0)) == Decimal(2)


@pytest.mark.parametrize(
    ("scope", "earned", "expected"),
    [
        (WS_A, "4000", "2.4"),  # 2 + 800 / 2000
        (WS_B, "1600", "3"),  # 3 + 0 / 1600
    ],
)
def test_earned_schedule_under_fifty_fifty_earned_value(
    scope: frozenset[str], earned: str, expected: str
) -> None:
    es = earned_schedule(cumulative_planned_value(PLAN, scope), Decimal(earned))
    assert es == Decimal(expected)


def test_earned_schedule_of_the_program_under_fifty_fifty() -> None:
    es = earned_schedule(cumulative_planned_value(PLAN, PROGRAM), Decimal(5600))
    assert es is not None
    assert _ratio(es) == Decimal("2.6667")  # 2 + 2400 / 3600


@pytest.mark.parametrize("earned", ["6000", "7000"])
def test_earned_schedule_is_capped_at_the_last_planned_week(earned: str) -> None:
    assert earned_schedule(cumulative_planned_value(PLAN, WS_A), Decimal(earned)) == Decimal(4)


def test_earned_schedule_is_undefined_without_a_plan() -> None:
    assert earned_schedule((Decimal(0),), Decimal(0)) is None


def test_schedule_variance_and_spi_in_time() -> None:
    es = 1 + Decimal(1000) / Decimal(2200)
    assert _ratio(schedule_variance_time(es, 3)) == Decimal("-1.5455")
    assert _ratio(spi_time(es, 3)) == Decimal("0.4848")
    assert schedule_variance_time(Decimal(2), 3) == Decimal(-1)
    assert _ratio(spi_time(Decimal(2), 3)) == Decimal("0.6667")


def test_late_at_completion_shows_in_time_not_in_money() -> None:
    # Week 6 of a 4-week plan, all Done: EV = PV = total plan, so SPI = 1 and SV = 0 ...
    plan_total = Decimal(6000)
    assert schedule_variance(plan_total, plan_total) == 0
    assert schedule_performance_index(plan_total, plan_total) == 1
    # ... but ES = 4, so SV(t) = -2 weeks and SPI(t) = 4 / 6.
    es = earned_schedule(cumulative_planned_value(PLAN, WS_A), plan_total)
    assert es == Decimal(4)
    assert schedule_variance_time(es, 6) == Decimal(-2)
    assert _ratio(spi_time(es, 6)) == Decimal("0.6667")


@pytest.mark.parametrize(
    ("variance", "behind"),
    [("-2", True), ("-1", True), ("-0.9999", False), ("0", False), ("0.5", False)],
)
def test_behind_schedule_when_slip_reaches_the_threshold(variance: str, behind: bool) -> None:
    assert is_behind_schedule(Decimal(variance), Decimal(1)) is behind


START = date(2026, 3, 2)  # a Monday: Program week 1 runs 2 to 8 March


def _at(day: str) -> datetime:
    return datetime.fromisoformat(f"{day}T16:00:00").replace(tzinfo=UTC)


@pytest.mark.parametrize(
    ("day", "week"),
    [("2026-03-02", 1), ("2026-03-08", 1), ("2026-03-09", 2), ("2026-03-27", 4), ("2026-04-08", 6)],
)
def test_week_of_counts_program_weeks_from_the_start_date(day: str, week: int) -> None:
    assert week_of(START, _at(day)) == week


def test_week_of_a_moment_before_the_start_is_week_1() -> None:
    assert week_of(START, _at("2026-02-27")) == 1


def _item(work_item_id: str, *history: tuple[str, str]) -> WorkItem:
    return WorkItem.model_validate(
        {
            "work_item_id": work_item_id,
            "workstream_id": "WS-A",
            "title": f"Item {work_item_id}",
            "type": "Task",
            "acceptance_criteria": ["Works"],
            "requirement_links": ["REQ-A-001"],
            "estimate_hours": "10",
            "owner_id": "P-001",
            "owner_role": "Consultant",
            "created_at": "2026-03-02T08:00:00Z",
            "baseline_start": "2026-03-02",
            "baseline_due": "2026-03-27",
            "current_start": "2026-03-02",
            "current_due": "2026-03-27",
            "status_history": [
                {"status": status, "changed_at": f"{day}T16:00:00Z"} for status, day in history
            ],
            "logged_hours": [],
            "dependency_ids": [],
            "on_critical_path": False,
            "severity": None,
        }
    )


def test_completion_week_is_the_week_the_last_earning_item_became_done() -> None:
    items = (
        _item("A-1", ("To Do", "2026-03-02"), ("Done", "2026-03-13")),  # week 2
        _item("A-2", ("To Do", "2026-03-02"), ("Done", "2026-04-08")),  # week 6
        _item("A-3", ("To Do", "2026-03-02"), ("Done", "2026-05-01")),  # earns nothing
    )
    assert completion_week(START, items, frozenset({"A-1", "A-2"})) == 6


def test_completion_week_is_undefined_while_an_earning_item_is_not_done() -> None:
    items = (
        _item("A-1", ("To Do", "2026-03-02"), ("Done", "2026-03-13")),
        _item("A-2", ("To Do", "2026-03-02"), ("In Progress", "2026-03-03")),
    )
    assert completion_week(START, items, frozenset({"A-1", "A-2"})) is None


def test_completion_week_is_undefined_without_earning_items() -> None:
    assert completion_week(START, (), frozenset()) is None


def test_actual_time_stops_at_the_completion_week() -> None:
    # Lipke: once the scope is complete, AT is its completion time, not the run week.
    assert actual_time(8, completed=6) == 6
    assert actual_time(6, completed=None) == 6
    assert actual_time(3, completed=4) == 3
