"""Expected finance figures: hand-checked week, EVM edge cases and generated-week identities."""

from __future__ import annotations

import json
import random
from dataclasses import replace
from datetime import UTC, date, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import ExpectedFinanceFigures
from delivery_contracts.context import Milestone
from delivery_contracts.finance import (
    ApprovedChangeRequest,
    ContingencyDrawdown,
    ContingencyReserve,
    Contract,
    MilestonePayment,
    PlannedValueEntry,
    RateCardEntry,
    WorkstreamBudget,
)
from delivery_contracts.program import Program, Workstream
from delivery_contracts.work_items import WorkItem
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.context_data import ContextSnapshot
from mcp_delivery_data.finance import FinanceSnapshot
from mcp_delivery_data.finance_figures import (
    ScopeTotals,
    cost_rate,
    earned_schedule,
    evm_figures,
    expected_finance,
    finance_figures,
)
from mcp_delivery_data.generator import (
    DEFAULT_START_DATE,
    GeneratedProgram,
    Snapshot,
    build_program,
    snapshot,
)

FIXTURE = Path(__file__).parent / "fixtures" / "finance_week_hand_checked.json"
WEEKS = range(1, 11)


def _fixture() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    return data


def _snapshot(raw: dict[str, Any]) -> Snapshot:
    """Build a Snapshot from the fixture's JSON records, validating each one."""
    return Snapshot(
        week=raw["week"],
        program=Program.model_validate(raw["program"]),
        workstreams=tuple(Workstream.model_validate(r) for r in raw["workstreams"]),
        people=(),
        work_items=tuple(WorkItem.model_validate(r) for r in raw["work_items"]),
        staffing=(),
        milestones=tuple(Milestone.model_validate(r) for r in raw["milestones"]),
        finance=FinanceSnapshot(
            contract=Contract.model_validate(raw["contract"]),
            rate_card=tuple(RateCardEntry.model_validate(r) for r in raw["rate_card"]),
            workstream_budgets=tuple(
                WorkstreamBudget.model_validate(r) for r in raw["workstream_budgets"]
            ),
            planned_value=tuple(PlannedValueEntry.model_validate(r) for r in raw["planned_value"]),
            contingency_reserve=ContingencyReserve.model_validate(raw["contingency_reserve"]),
            contingency_drawdowns=tuple(
                ContingencyDrawdown.model_validate(r) for r in raw["contingency_drawdowns"]
            ),
            milestone_payments=tuple(
                MilestonePayment.model_validate(r) for r in raw["milestone_payments"]
            ),
            change_requests=tuple(
                ApprovedChangeRequest.model_validate(r) for r in raw["change_requests"]
            ),
        ),
        context=ContextSnapshot((), (), (), (), ()),
        transcripts=(),
    )


@pytest.fixture(scope="module")
def generated() -> GeneratedProgram:
    clock = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
    # Seeded, reproducible test data; not cryptography.
    return build_program(7, clock, random.Random(7))  # noqa: S311


def test_hand_checked_week_is_reproduced_exactly() -> None:
    data = _fixture()
    expected = ExpectedFinanceFigures.model_validate(data["expected"])
    figures = finance_figures(_snapshot(data["snapshot"]))
    assert figures.model_dump(mode="json") == expected.model_dump(mode="json")


def test_hand_checked_planned_margin_matches_the_contract() -> None:
    view = _snapshot(_fixture()["snapshot"])
    assert finance_figures(view).planned_margin == view.finance.contract.planned_margin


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
)


@pytest.mark.parametrize(
    ("on", "rate"),
    [(date(2026, 3, 2), Decimal(100)), (date(2026, 3, 15), Decimal(100)), (date(2026, 3, 16), 120)],
)
def test_cost_rate_takes_the_latest_entry_on_or_before_the_date(on: date, rate: Decimal) -> None:
    assert cost_rate(RATES, "Consultant", on) == rate


def test_cost_rate_for_a_missing_role_names_the_role() -> None:
    with pytest.raises(KeyError, match="Architect"):
        cost_rate(RATES, "Architect", date(2026, 3, 2))


def test_cost_rate_before_any_entry_is_effective_names_the_role() -> None:
    with pytest.raises(KeyError, match="Consultant"):
        cost_rate(RATES, "Consultant", date(2026, 3, 1))


def test_earned_schedule_interpolates_between_weeks() -> None:
    pv = {1: Decimal(1000), 2: Decimal(2200), 3: Decimal(3600)}
    assert earned_schedule(pv, Decimal(2000)) == 1 + Decimal(1000) / Decimal(2200)


def test_earned_schedule_past_last_pv_week_is_the_last_week() -> None:
    pv = {1: Decimal(1000), 2: Decimal(2200)}
    assert earned_schedule(pv, Decimal(3200)) == 2
    assert earned_schedule(pv, Decimal(5000)) == 2


def test_earned_schedule_without_pv_is_zero() -> None:
    assert earned_schedule({}, Decimal(0)) == 0


def _totals(**overrides: Any) -> ScopeTotals:
    base = ScopeTotals(
        scope_id="WS-A",
        planned_value=Decimal(1000),
        earned_value=Decimal(500),
        actual_cost=Decimal(1000),
        budget_at_completion=Decimal(1000),
        burn_hours=Decimal(10),
        planned_value_by_week={1: Decimal(1000)},
    )
    return replace(base, **overrides)


def test_spent_budget_gives_no_tcpi() -> None:
    figures = evm_figures(_totals(), week=1)
    assert figures.tcpi is None
    assert figures.cpi == Decimal("0.5000")
    assert figures.eac == Decimal("2000.00")


def test_actual_cost_over_budget_gives_no_tcpi() -> None:
    figures = evm_figures(_totals(actual_cost=Decimal(1500)), week=1)
    assert figures.tcpi is None
    assert figures.eac == Decimal("3000.00")


def test_etc_and_vac_round_once_from_the_unrounded_eac() -> None:
    # AC can carry sub-cent amounts (tenths of an hour x a cent rate).
    # EAC = 1000 x 1000.004 / 300 = 3333.34666... -> 3333.35.
    # ETC = 3333.34666... - 1000.004 = 2333.34266... -> 2333.34 (from the rounded EAC: 2333.35).
    # VAC = 1000 - 3333.34666... = -2333.34666... -> -2333.35.
    figures = evm_figures(
        _totals(earned_value=Decimal(300), actual_cost=Decimal("1000.004")), week=1
    )
    assert figures.eac == Decimal("3333.35")
    assert figures.etc == Decimal("2333.34")
    assert figures.vac == Decimal("-2333.35")


def test_no_earned_value_leaves_cost_forecasts_undefined() -> None:
    figures = evm_figures(_totals(earned_value=Decimal(0)), week=1)
    assert (figures.cpi, figures.eac, figures.etc, figures.vac) == (None, None, None, None)
    assert figures.spi == 0


def test_no_planned_value_gives_no_spi() -> None:
    figures = evm_figures(
        _totals(planned_value=Decimal(0), planned_value_by_week={}, earned_value=Decimal(0)), week=1
    )
    assert figures.spi is None
    assert figures.earned_schedule == 0


def test_no_actual_cost_gives_no_cpi() -> None:
    figures = evm_figures(_totals(actual_cost=Decimal(0)), week=1)
    assert figures.cpi is None
    assert figures.eac is None


def test_no_earned_value_leaves_forecast_margin_undefined() -> None:
    raw = _fixture()["snapshot"]
    raw["work_items"] = [
        item | {"status_history": item["status_history"][:2]} for item in raw["work_items"]
    ]
    figures = finance_figures(_snapshot(raw))
    assert figures.forecast_margin is None
    assert figures.margin_vs_plan is None


def test_margin_vs_plan_is_zero_when_on_budget_and_nothing_drawn() -> None:
    raw = _fixture()["snapshot"]
    raw["contingency_drawdowns"] = []
    # Only A-1 is Done; its 22 hours at 100 cost 2200 against a PV of 2000. Log 20 hours.
    raw["work_items"] = [
        item | {"logged_hours": [{"week": 1, "person_id": "P-001", "hours": "20"}]}
        if item["work_item_id"] == "A-1"
        else item | {"logged_hours": []}
        for item in raw["work_items"]
    ]
    figures = finance_figures(_snapshot(raw))
    program = figures.evm[0]
    assert program.eac == program.budget_at_completion
    assert figures.margin_vs_plan == 0


@pytest.mark.parametrize("week", WEEKS)
def test_generated_week_identities(generated: GeneratedProgram, week: int) -> None:
    view = snapshot(generated, week)
    figures = expected_finance(generated, week)
    assert figures.week == week
    assert [e.scope_id for e in figures.evm] == [
        view.program.program_id,
        *(ws.workstream_id for ws in view.workstreams),
    ]
    for evm in figures.evm:
        assert evm.cost_variance == evm.earned_value - evm.actual_cost
        assert evm.schedule_variance == evm.earned_value - evm.planned_value
    used = sum((d.amount for d in view.finance.contingency_drawdowns), Decimal(0))
    assert figures.contingency_used == used
    assert figures.contingency_remaining == view.finance.contingency_reserve.amount - used
    assert figures.planned_margin == view.finance.contract.planned_margin
    program = figures.evm[0]
    if figures.forecast_margin is not None:
        assert program.eac is not None
        crs = sum((cr.value for cr in view.finance.change_requests), Decimal(0))
        contract_value = view.finance.contract.contract_value
        assert figures.forecast_margin == (
            contract_value + crs - program.eac - figures.contingency_remaining
        )
        assert figures.margin_vs_plan == figures.forecast_margin - figures.planned_margin
    late = [m for m in view.milestones if m.forecast_date > m.baseline_date]
    assert figures.penalty_exposure == sum((m.penalty or Decimal(0) for m in late), Decimal(0))
    assert figures.bonus_at_risk == sum((m.bonus or Decimal(0) for m in late), Decimal(0))
