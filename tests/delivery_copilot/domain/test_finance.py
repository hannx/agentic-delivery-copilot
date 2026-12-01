"""Finance formulas: cost, Planned and Earned Value, EAC, margins, exposure and burn.

Every expected value below was worked out by hand from the records in this file (and
matches the hand-checked week of the generator's tests); none came from running the code.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from delivery_contracts.context import Milestone
from delivery_contracts.finance import (
    ApprovedChangeRequest,
    ContingencyDrawdown,
    PlannedValueEntry,
    RateCardEntry,
)
from delivery_contracts.program_config import CreditingRule
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.errors import FactComputationError
from delivery_copilot.domain.finance import (
    ScopeTotals,
    actual_cost,
    burn_vs_plan,
    contingency_used,
    cost_rate,
    credited_share,
    earned_value,
    estimate_at_completion,
    forecast_margin,
    income,
    is_overspent,
    local_burn_work_item_ids,
    margin_vs_plan,
    milestone_exposure,
    planned_margin,
    planned_value_to_date,
    scope_totals,
)

START = date(2026, 3, 2)
RATES = (
    RateCardEntry(
        role="Consultant",
        hourly_bill_rate=Decimal(150),
        hourly_cost_rate=Decimal(100),
        effective_from=date(2026, 3, 2),
    ),
    RateCardEntry(
        role="Consultant",
        hourly_bill_rate=Decimal(170),
        hourly_cost_rate=Decimal(120),
        effective_from=date(2026, 3, 16),
    ),
    RateCardEntry(
        role="Developer",
        hourly_bill_rate=Decimal(120),
        hourly_cost_rate=Decimal(80),
        effective_from=date(2026, 3, 2),
    ),
)


def _item(
    work_item_id: str,
    role: str,
    hours: dict[int, str],
    *,
    done: bool = False,
    started: bool = False,
) -> WorkItem:
    statuses = [{"status": "To Do", "changed_at": datetime(2026, 3, 2, 8, tzinfo=UTC)}]
    if started:
        statuses.append(
            {"status": "In Progress", "changed_at": datetime(2026, 3, 2, 9, tzinfo=UTC)}
        )
    if done:
        statuses.append({"status": "Done", "changed_at": datetime(2026, 3, 13, 16, tzinfo=UTC)})
    return WorkItem.model_validate(
        {
            "work_item_id": work_item_id,
            "workstream_id": "WS-A",
            "title": f"Item {work_item_id}",
            "type": "Task",
            "owner_role": role,
            "owner_id": "P-001",
            "logged_hours": [
                {"week": week, "person_id": "P-001", "hours": value}
                for week, value in hours.items()
            ],
            "status_history": statuses,
            "created_at": datetime(2026, 3, 2, 8, tzinfo=UTC),
            "baseline_start": START,
            "baseline_due": date(2026, 3, 27),
            "current_start": START,
            "current_due": date(2026, 3, 27),
            "acceptance_criteria": ["Works"],
            "requirement_links": [],
            "dependency_ids": [],
            "on_critical_path": False,
        }
    )


ITEMS = (
    _item("A-1", "Consultant", {1: "10", 2: "12"}, done=True),
    _item("A-2", "Developer", {2: "10", 3: "15"}),
    _item("A-3", "Consultant", {3: "8"}),
)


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
)


# --- cost ---


def test_cost_rate_takes_the_latest_entry_effective_on_the_day() -> None:
    assert cost_rate(RATES, "Consultant", date(2026, 3, 9)) == Decimal(100)
    assert cost_rate(RATES, "Consultant", date(2026, 3, 16)) == Decimal(120)


def test_a_role_without_a_rate_fails_the_computation() -> None:
    with pytest.raises(FactComputationError, match="Tester"):
        cost_rate(RATES, "Tester", date(2026, 3, 16))
    with pytest.raises(FactComputationError, match="Developer"):
        cost_rate(RATES, "Developer", date(2026, 3, 1))


def test_actual_cost_prices_each_week_at_its_monday_rate() -> None:
    # A-1: 10 h x 100 + 12 h x 100; A-2: 25 h x 80; A-3 (week 3, from 16 March): 8 h x 120.
    assert actual_cost(ITEMS, RATES, START, week=3) == Decimal(5160)


def test_actual_cost_ignores_hours_logged_after_the_week() -> None:
    # Up to week 2: A-1 2200, A-2 10 h x 80.
    assert actual_cost(ITEMS, RATES, START, week=2) == Decimal(3000)


# --- Planned and Earned Value ---


def test_planned_value_to_date_sums_the_scope_up_to_the_week() -> None:
    ids = {"A-1", "A-2", "A-3"}
    assert planned_value_to_date(PLAN, ids, week=3) == Decimal(5200)
    assert planned_value_to_date(PLAN, ids, week=1) == Decimal(1000)


def test_earned_value_credits_the_full_plan_of_done_items_only() -> None:
    assert earned_value(PLAN, ITEMS, rule="0/100") == Decimal(2000)


def test_fifty_fifty_credits_half_once_started_and_the_rest_when_done() -> None:
    started = _item("A-2", "Developer", {}, started=True)
    # A-1 Done: 2000; A-2 started: half of 2400 = 1200; A-3 still To Do: 0.
    assert earned_value(PLAN, (ITEMS[0], started, ITEMS[2]), rule="50/50") == Decimal(3200)


def test_fifty_fifty_credits_nothing_while_every_item_is_to_do() -> None:
    to_do = (_item("A-2", "Developer", {}), _item("A-3", "Consultant", {}))
    assert earned_value(PLAN, to_do, rule="50/50") == Decimal(0)


def _with_status(status: str) -> WorkItem:
    item = _item("A-2", "Developer", {})
    history = [*item.status_history]
    if status != "To Do":
        history.append(
            history[0].model_copy(
                update={
                    "status": WorkItemStatus(status),
                    "changed_at": datetime(2026, 3, 3, 9, tzinfo=UTC),
                }
            )
        )
    return item.model_copy(update={"status_history": tuple(history)})


@pytest.mark.parametrize(
    ("rule", "status", "share"),
    [
        ("50/50", "To Do", "0"),
        ("50/50", "In Progress", "0.5"),
        ("50/50", "Blocked", "0.5"),
        ("50/50", "In Review", "0.5"),
        ("50/50", "Reopened", "0.5"),
        ("50/50", "Done", "1"),
        ("0/100", "Reopened", "0"),
        ("0/100", "In Progress", "0"),
        ("0/100", "Done", "1"),
    ],
)
def test_credited_share_by_rule_and_latest_status(
    rule: CreditingRule, status: str, share: str
) -> None:
    assert credited_share(_with_status(status), rule) == Decimal(share)


def test_scope_totals_bring_the_figures_together() -> None:
    totals = scope_totals(
        ITEMS, PLAN, RATES, budget=Decimal(6000), start=START, week=3, rule="0/100"
    )
    assert totals == ScopeTotals(
        planned_value=Decimal(5200),
        earned_value=Decimal(2000),
        actual_cost=Decimal(5160),
        budget=Decimal(6000),
    )


def test_scope_totals_apply_the_crediting_rule() -> None:
    started = (ITEMS[0], _item("A-2", "Developer", {}, started=True), ITEMS[2])
    totals = scope_totals(
        started, PLAN, RATES, budget=Decimal(6000), start=START, week=3, rule="50/50"
    )
    assert totals.earned_value == Decimal(3200)


# --- forecast and margins ---


def test_eac_is_budget_over_cpi() -> None:
    assert estimate_at_completion(Decimal(6000), Decimal(5160), Decimal(2000)) == Decimal(15480)
    assert estimate_at_completion(Decimal(9200), Decimal(6760), Decimal(2000)) == Decimal(31096)


@pytest.mark.parametrize(("actual", "earned"), [("0", "2000"), ("5160", "0")])
def test_eac_is_undefined_without_earned_value_or_cost(actual: str, earned: str) -> None:
    assert estimate_at_completion(Decimal(6000), Decimal(actual), Decimal(earned)) is None


def test_eac_stays_unrounded() -> None:
    assert estimate_at_completion(Decimal(100), Decimal(1), Decimal(3)) == Decimal(100) / 3


def test_income_adds_approved_change_requests() -> None:
    change = ApprovedChangeRequest(
        change_request_id="CR-001",
        title="Extra report",
        approved_on=date(2026, 2, 2),
        value=Decimal(500),
        added_hours=Decimal(5),
    )
    assert income(Decimal(12000), (change,)) == Decimal(12500)


def test_margins_follow_the_answer_key_formulas() -> None:
    planned = planned_margin(Decimal(12500), Decimal(9200), Decimal(800))
    assert planned == Decimal(2500)
    forecast = forecast_margin(Decimal(12500), Decimal(31096), Decimal(450))
    assert forecast == Decimal(-19046)
    assert margin_vs_plan(forecast, planned) == Decimal(-21546)


def test_contingency_used_sums_the_drawdowns() -> None:
    drawdowns = (
        ContingencyDrawdown(drawdown_id="CD-001", week=2, amount=Decimal(200), reason="Overrun"),
        ContingencyDrawdown(drawdown_id="CD-002", week=3, amount=Decimal(150), reason="Effort"),
    )
    assert contingency_used(drawdowns) == Decimal(350)
    assert contingency_used(()) == Decimal(0)


# --- Milestone exposure ---


def _milestone(forecast: date, penalty: str | None, bonus: str | None) -> Milestone:
    return Milestone(
        milestone_id="MS-01",
        name="First",
        baseline_date=date(2026, 3, 13),
        forecast_date=forecast,
        penalty=None if penalty is None else Decimal(penalty),
        bonus=None if bonus is None else Decimal(bonus),
    )


def test_a_late_milestone_exposes_its_penalty_and_puts_its_bonus_at_risk() -> None:
    exposure = milestone_exposure(_milestone(date(2026, 3, 20), "1000", "300"))
    assert (exposure.penalty, exposure.bonus) == (Decimal(1000), Decimal(300))


def test_an_on_time_milestone_exposes_nothing() -> None:
    exposure = milestone_exposure(_milestone(date(2026, 3, 13), "1000", "300"))
    assert (exposure.penalty, exposure.bonus) == (Decimal(0), Decimal(0))


def test_a_milestone_without_a_term_has_no_exposure_for_it() -> None:
    exposure = milestone_exposure(_milestone(date(2026, 3, 20), None, "300"))
    assert (exposure.penalty, exposure.bonus) == (None, Decimal(300))


# --- burn ---


def test_burn_vs_plan_is_actual_cost_over_planned_value_to_date() -> None:
    assert burn_vs_plan(Decimal("73664.00"), Decimal("65023.00")) == Decimal("73664.00") / Decimal(
        "65023.00"
    )
    assert burn_vs_plan(Decimal(10), Decimal(0)) is None


@pytest.mark.parametrize(("burn", "overspent"), [("1.15", False), ("1.1501", True), ("0.9", False)])
def test_overspend_is_strictly_more_than_the_threshold_over_plan(
    burn: str, overspent: bool
) -> None:
    assert is_overspent(Decimal(burn), Decimal("0.15")) is overspent


# --- local burn ---


def _estimated(
    work_item_id: str, estimate: str | None, hours: dict[int, str], workstream_id: str = "WS-B"
) -> WorkItem:
    base = _item(work_item_id, "Developer", hours)
    return base.model_copy(
        update={
            "workstream_id": workstream_id,
            "estimate_hours": None if estimate is None else Decimal(estimate),
        }
    )


RATIO = Decimal("1.5")


def test_local_burn_items_have_logged_at_least_ratio_times_their_estimate() -> None:
    items = (
        _estimated("B-2", "10", {3: "15"}),  # exactly 1.5 x: at local burn
        _estimated("B-1", "40", {2: "30", 3: "30"}),  # 60 of 40: 1.5 x
        _estimated("B-3", "40", {3: "59"}),  # 59 of 40: below
    )
    assert local_burn_work_item_ids(items, "WS-B", week=3, ratio=RATIO) == ("B-1", "B-2")


def test_local_burn_needs_a_positive_estimate() -> None:
    items = (
        _estimated("B-1", None, {3: "50"}),
        _estimated("B-2", "0", {3: "50"}),
    )
    assert local_burn_work_item_ids(items, "WS-B", week=3, ratio=RATIO) == ()


def test_local_burn_counts_only_hours_up_to_the_week() -> None:
    items = (_estimated("B-1", "40", {3: "40", 4: "40"}),)
    assert local_burn_work_item_ids(items, "WS-B", week=3, ratio=RATIO) == ()
    assert local_burn_work_item_ids(items, "WS-B", week=4, ratio=RATIO) == ("B-1",)


def test_local_burn_is_limited_to_the_workstream() -> None:
    items = (_estimated("A-1", "10", {3: "20"}, workstream_id="WS-A"),)
    assert local_burn_work_item_ids(items, "WS-B", week=3, ratio=RATIO) == ()


def test_local_burn_follows_the_ratio() -> None:
    items = (_estimated("B-1", "10", {3: "20"}),)  # 2 x its Estimate
    assert local_burn_work_item_ids(items, "WS-B", week=3, ratio=Decimal(3)) == ()
    assert local_burn_work_item_ids(items, "WS-B", week=3, ratio=Decimal(2)) == ("B-1",)


def test_a_repeated_work_item_record_is_listed_once() -> None:
    item = _estimated("B-1", "10", {3: "20"})
    assert local_burn_work_item_ids((item, item), "WS-B", week=3, ratio=RATIO) == ("B-1",)
