"""Finance plan: contract, rate card, Planned Value, budgets, contingency and Milestone terms."""

from __future__ import annotations

import json
import random
from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime, time
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import DataDefectType
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import validate_records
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
from delivery_contracts.program import StaffingRecord
from delivery_contracts.work_items import (
    StatusChange,
    WeeklyHours,
    WorkItem,
    WorkItemStatus,
    WorkItemType,
)
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.finance import (
    FINANCE_FILES,
    draw_rate_card,
    plan_finance,
    planned_value_entries,
    unlinked_drawdown_defect,
)
from mcp_delivery_data.finance_figures import cost_rate
from mcp_delivery_data.generator import (
    DEFAULT_START_DATE,
    SNAPSHOT_FILES,
    GeneratedProgram,
    build_program,
    write_program,
)
from mcp_delivery_data.milestones import plan_milestones
from mcp_delivery_data.structure import CLIENT_ROLES, WORKSTREAMS, build_structure
from mcp_delivery_data.work_items import WorkItemPlan, is_known, plan_work_items

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
WEEKS = range(1, 11)
CENT = Decimal("0.01")
LIST_FILES: dict[str, tuple[type[ContractModel], tuple[str, ...]]] = {
    "rate_card": (RateCardEntry, ("role", "effective_from")),
    "workstream_budgets": (WorkstreamBudget, ("workstream_id",)),
    "planned_value": (PlannedValueEntry, ("work_item_id", "week")),
    "contingency_drawdowns": (ContingencyDrawdown, ("drawdown_id",)),
    "milestone_payments": (MilestonePayment, ("milestone_id",)),
    "change_requests": (ApprovedChangeRequest, ("change_request_id",)),
}
MONEY_FIELDS: dict[str, tuple[str, ...]] = {
    "rate_card": ("hourly_bill_rate", "hourly_cost_rate"),
    "workstream_budgets": ("budget",),
    "planned_value": ("planned_value",),
    "contingency_drawdowns": ("amount",),
    "milestone_payments": ("amount",),
    "change_requests": ("value",),
}


def _rng(seed: int) -> random.Random:
    # Seeded, reproducible test data; not cryptography.
    return random.Random(seed)  # noqa: S311


@pytest.fixture(scope="module")
def generated() -> GeneratedProgram:
    return build_program(7, CLOCK, _rng(7))


@pytest.fixture(scope="module")
def written(generated: GeneratedProgram, tmp_path_factory: pytest.TempPathFactory) -> Path:
    return write_program(generated, tmp_path_factory.mktemp("finance"))


def _load(root: Path, week: int, name: str) -> Any:
    return json.loads((root / f"week-{week:02d}" / f"{name}.json").read_text())


def _rates(root: Path) -> dict[str, Decimal]:
    return {r["role"]: Decimal(r["hourly_cost_rate"]) for r in _load(root, 10, "rate_card")}


def test_snapshot_files_include_the_eight_finance_files() -> None:
    assert FINANCE_FILES == (
        "contract",
        "rate_card",
        "workstream_budgets",
        "planned_value",
        "contingency_reserve",
        "contingency_drawdowns",
        "milestone_payments",
        "change_requests",
    )
    assert set(FINANCE_FILES) <= set(SNAPSHOT_FILES)
    assert len(SNAPSHOT_FILES) == len(set(SNAPSHOT_FILES))


@pytest.mark.parametrize("week", WEEKS)
def test_finance_files_validate_sorted_with_nothing_quarantined(written: Path, week: int) -> None:
    Contract.model_validate(_load(written, week, "contract"))
    ContingencyReserve.model_validate(_load(written, week, "contingency_reserve"))
    for name, (model, key) in LIST_FILES.items():
        raw = _load(written, week, name)
        assert validate_records(model, raw, source=name).quarantined_count == 0
        keys = [tuple(record[field] for field in key) for record in raw]
        assert keys == sorted(keys), name
        assert len(set(keys)) == len(keys), name


@pytest.mark.parametrize("week", WEEKS)
def test_drawdowns_link_known_work_items_except_one(
    generated: GeneratedProgram, written: Path, week: int
) -> None:
    known = {raw["work_item_id"] for raw in _load(written, week, "work_items")}
    drawdowns = [
        ContingencyDrawdown.model_validate(r) for r in _load(written, week, "contingency_drawdowns")
    ]
    assert all(d.week <= week for d in drawdowns)
    unlinked = [d for d in drawdowns if d.work_item_id is None]
    assert all(d.work_item_id in known for d in drawdowns if d.work_item_id is not None)
    assert all(d.risk_id is None and d.dependency_id is None for d in drawdowns)
    defect = unlinked_drawdown_defect(generated.finance)
    assert [d.drawdown_id for d in unlinked] == (
        list(defect.drawdown_ids) if defect.detection_week <= week else []
    )


def test_seeded_unlinked_drawdown_is_one_expected_defect(
    generated: GeneratedProgram, written: Path
) -> None:
    defect = unlinked_drawdown_defect(generated.finance)
    assert defect.defect_type is DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN
    drawdowns = _load(written, 10, "contingency_drawdowns")
    unlinked = [d for d in drawdowns if d["work_item_id"] is None]
    assert [d["drawdown_id"] for d in unlinked] == list(defect.drawdown_ids)
    assert unlinked[0]["week"] == defect.detection_week
    assert len(drawdowns) > 1


def test_drawdowns_never_exceed_the_reserve(written: Path) -> None:
    reserve = Decimal(_load(written, 10, "contingency_reserve")["amount"])
    drawn = sum(Decimal(d["amount"]) for d in _load(written, 10, "contingency_drawdowns"))
    assert 0 < drawn <= reserve


def test_linked_drawdowns_cover_real_overruns(generated: GeneratedProgram, written: Path) -> None:
    """Linked drawdowns cover slipped overruns, and the planted Bank Gateway overruns (SL-1)."""
    plans = {plan.work_item_id: plan for plan in generated.work_item_plans}
    planted = set(generated.storylines.bank_gateway.work_item_ids)
    rates = _rates(written)
    for raw in _load(written, 10, "contingency_drawdowns"):
        if raw["work_item_id"] is None:
            continue
        plan = plans[raw["work_item_id"]]
        assert plan.estimate_hours is not None
        logged = sum((entry.hours for entry in plan.logged_hours), Decimal(0))
        assert plan.actual_end_week > plan.baseline_end_week or plan.work_item_id in planted
        assert plan.actual_end_week <= 10
        assert logged > plan.estimate_hours
        assert raw["week"] == plan.actual_end_week
        assert Decimal(raw["amount"]) == (logged - plan.estimate_hours) * rates[plan.owner_role]


def test_static_records_are_the_same_every_week(written: Path) -> None:
    for name in (
        "contract",
        "rate_card",
        "workstream_budgets",
        "contingency_reserve",
        "milestone_payments",
        "change_requests",
    ):
        first = _load(written, 1, name)
        assert all(_load(written, week, name) == first for week in WEEKS), name


@pytest.mark.parametrize("week", WEEKS)
def test_planned_value_only_for_known_work_items(
    generated: GeneratedProgram, written: Path, week: int
) -> None:
    known = {
        p.work_item_id
        for p in generated.work_item_plans
        if is_known(p, week) and p.estimate_hours is not None
    }
    # The planted Work Item without an Estimate (FR-2) has no Planned Value.
    assert {e["work_item_id"] for e in _load(written, week, "planned_value")} == known


def test_week_ten_planned_value_adds_up_to_budgets(written: Path) -> None:
    items = {raw["work_item_id"]: raw for raw in _load(written, 10, "work_items")}
    pv_by_workstream: dict[str, Decimal] = defaultdict(Decimal)
    for entry in _load(written, 10, "planned_value"):
        pv_by_workstream[items[entry["work_item_id"]]["workstream_id"]] += Decimal(
            entry["planned_value"]
        )
    budgets = {b["workstream_id"]: b for b in _load(written, 10, "workstream_budgets")}
    assert {ws: Decimal(b["budget"]) for ws, b in budgets.items()} == pv_by_workstream
    hours: dict[str, Decimal] = defaultdict(Decimal)
    for item in items.values():
        hours[item["workstream_id"]] += Decimal(item["estimate_hours"] or 0)
    assert {ws: Decimal(b["budget_hours"]) for ws, b in budgets.items()} == hours
    bac = sum(pv_by_workstream.values(), Decimal(0))
    assert bac == sum((Decimal(b["budget"]) for b in budgets.values()), Decimal(0))


def test_planned_value_per_work_item_is_estimate_times_rate(written: Path) -> None:
    rates = _rates(written)
    items = {raw["work_item_id"]: raw for raw in _load(written, 10, "work_items")}
    total: dict[str, Decimal] = defaultdict(Decimal)
    for entry in _load(written, 10, "planned_value"):
        total[entry["work_item_id"]] += Decimal(entry["planned_value"])
    for work_item_id, raw in items.items():
        expected = Decimal(raw["estimate_hours"] or 0) * rates[raw["owner_role"]]
        assert total[work_item_id] == expected


def test_every_money_field_is_a_json_string(written: Path) -> None:
    for name, fields in MONEY_FIELDS.items():
        for record in _load(written, 10, name):
            assert all(isinstance(record[field], str) for field in fields), name
    contract = _load(written, 10, "contract")
    assert isinstance(contract["contract_value"], str)
    assert isinstance(contract["planned_margin"], str)
    assert isinstance(_load(written, 10, "contingency_reserve")["amount"], str)
    for milestone in _load(written, 10, "milestones"):
        assert milestone["penalty"] is None or isinstance(milestone["penalty"], str)
        assert milestone["bonus"] is None or isinstance(milestone["bonus"], str)


def test_cost_per_workstream_week_equals_staffed_capacity_times_rate(
    generated: GeneratedProgram, written: Path
) -> None:
    """Cost is capacity x rate, except the planted exceptions, stated explicitly.

    Integrations costs more in the Bank Gateway overtime weeks (SL-1); in the wrong-hours
    week (FR-2) one person's week is booked in another Workstream, at its owner's rate.
    """
    rates = _rates(written)
    cost: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    for raw in _load(written, 10, "work_items"):
        item = WorkItem.model_validate(raw)
        for entry in item.logged_hours:
            cost[item.workstream_id, entry.week] += entry.hours * rates[item.owner_role]
    expected: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    for raw in _load(written, 10, "staffing"):
        record = StaffingRecord.model_validate(raw)
        # Capacity computed here, independently of the production formula.
        capacity = Decimal(40) * record.allocation * (5 - record.absence_days) / 5
        expected[record.workstream_id, record.week] += capacity * rates[record.role]
    bank = generated.storylines.bank_gateway
    plans = {p.work_item_id: p for p in generated.work_item_plans}
    overtime_weeks = {
        e.week
        for i in bank.work_item_ids
        for e in plans[i].logged_hours
        if e.person_id != plans[i].owner_id
    }
    defects = generated.storylines.defects
    wrong = plans[defects.wrong_hours_id]
    wrong_week = next(
        e.week for e in wrong.logged_hours if e.person_id == defects.wrong_hours_person_id
    )
    home = generated.structure.workstream_of[defects.wrong_hours_person_id]
    exceptions = {("WS-INT", week) for week in overtime_weeks}
    exceptions |= {(home, wrong_week), (wrong.workstream_id, wrong_week)}
    for key in set(cost) | set(expected):
        if key in exceptions:
            continue
        assert cost[key] == expected[key], key
    for key in exceptions:
        if key[0] == "WS-INT" and key[0] not in (home, wrong.workstream_id):
            assert cost[key] > expected[key], key


def test_rate_card_covers_every_role_and_client_roles_cost_nothing(written: Path) -> None:
    rates = _load(written, 10, "rate_card")
    roles = {role for spec in WORKSTREAMS for role in spec.roles}
    assert {r["role"] for r in rates} == roles
    for rate in rates:
        cost = Decimal(rate["hourly_cost_rate"])
        if rate["role"] in CLIENT_ROLES:
            assert cost == 0
            assert Decimal(rate["hourly_bill_rate"]) == 0
        else:
            assert 0 < cost < Decimal(rate["hourly_bill_rate"])


def test_planned_margin_is_contract_plus_change_requests_minus_cost(written: Path) -> None:
    contract = Contract.model_validate(_load(written, 10, "contract"))
    crs = sum(Decimal(cr["value"]) for cr in _load(written, 10, "change_requests"))
    budgets = sum(Decimal(b["budget"]) for b in _load(written, 10, "workstream_budgets"))
    reserve = Decimal(_load(written, 10, "contingency_reserve")["amount"])
    assert contract.planned_margin == contract.contract_value + crs - budgets - reserve
    assert 0 < contract.planned_margin < contract.contract_value


def test_change_requests_are_approved_before_the_program_starts(
    generated: GeneratedProgram, written: Path
) -> None:
    contract = Contract.model_validate(_load(written, 10, "contract"))
    for raw in _load(written, 10, "change_requests"):
        cr = ApprovedChangeRequest.model_validate(raw)
        assert contract.signed_on < cr.approved_on < generated.calendar.start


def test_milestone_payments_add_up_to_the_contract_value(written: Path) -> None:
    contract = Contract.model_validate(_load(written, 10, "contract"))
    payments = [
        MilestonePayment.model_validate(r) for r in _load(written, 10, "milestone_payments")
    ]
    milestones = {
        m.milestone_id: m
        for m in (Milestone.model_validate(r) for r in _load(written, 10, "milestones"))
    }
    assert sum((p.amount for p in payments), Decimal(0)) == contract.contract_value
    assert {p.milestone_id for p in payments} == set(milestones)
    for payment in payments:
        assert payment.due_date == milestones[payment.milestone_id].baseline_date
    # The first four pay 10%, 20%, 20% and 20%; the contract value is whole thousands.
    shares = [Decimal("0.10"), Decimal("0.20"), Decimal("0.20"), Decimal("0.20")]
    assert [p.amount for p in payments[:4]] == [contract.contract_value * s for s in shares]


def test_milestones_carry_penalty_and_bonus_terms(written: Path) -> None:
    milestones = [Milestone.model_validate(r) for r in _load(written, 10, "milestones")]
    assert all(m.penalty is not None and m.penalty > 0 for m in milestones)
    assert [m.bonus is not None for m in milestones] == [False, False, False, False, True]
    for week in WEEKS:
        assert (
            _load(written, week, "milestones")[0]["penalty"]
            == (_load(written, 10, "milestones")[0]["penalty"])
        )


def test_finance_draws_leave_the_work_item_plans_unchanged(generated: GeneratedProgram) -> None:
    """Base plans equal the generator's, except the Work Items the storyline plan touched."""
    rng = _rng(7)
    calendar = ProgramCalendar.from_clock(CLOCK)
    structure = build_structure(calendar, rng)
    plans = plan_work_items(structure, calendar, rng)
    storylines = generated.storylines
    final = {p.work_item_id: p for p in generated.work_item_plans}
    for plan in plans:
        if plan.work_item_id in storylines.touched_ids:
            continue
        new_id = storylines.id_map[plan.work_item_id]
        assert final[new_id] == replace(plan, work_item_id=new_id)


def _plan(estimate: str, start: int, end: int) -> WorkItemPlan:
    calendar = ProgramCalendar(DEFAULT_START_DATE)
    created = calendar.at(1, 0, 8)
    return WorkItemPlan(
        work_item_id="FIN-101",
        workstream_id="WS-FIN",
        title="Configure ledger",
        type=WorkItemType.TASK,
        severity=None,
        owner_role="Functional Consultant",
        owner_id="P-003",
        estimate_hours=Decimal(estimate),
        logged_hours=(),
        status_history=(StatusChange(status=WorkItemStatus.TO_DO, changed_at=created),),
        created_at=created,
        start_week=start,
        baseline_end_week=end,
        actual_end_week=end,
        acceptance_criteria=("Ledger posts",),
        requirement_links=("REQ-FIN-001",),
        on_critical_path=False,
        calendar=calendar,
    )


def test_planned_value_spreads_by_capacity_and_last_week_takes_the_rest() -> None:
    capacity = {1: Decimal(40), 2: Decimal(20), 3: Decimal(40)}
    entries = planned_value_entries(_plan("10", 1, 3), Decimal("33.33"), capacity.__getitem__)
    # 333.30 split 40:20:40 -> 133.32, 66.66, and the rest 133.32.
    assert [(e.week, e.planned_value) for e in entries] == [
        (1, Decimal("133.32")),
        (2, Decimal("66.66")),
        (3, Decimal("133.32")),
    ]


def test_planned_value_with_no_planned_capacity_goes_to_the_last_week() -> None:
    entries = planned_value_entries(_plan("12", 2, 4), Decimal(100), lambda _week: Decimal(0))
    assert [(e.week, e.planned_value) for e in entries] == [
        (2, Decimal(0)),
        (3, Decimal(0)),
        (4, Decimal(1200)),
    ]


def test_penalty_and_bonus_are_shares_of_their_payment(written: Path) -> None:
    contract = Contract.model_validate(_load(written, 10, "contract"))
    payments = {
        raw["milestone_id"]: MilestonePayment.model_validate(raw)
        for raw in _load(written, 10, "milestone_payments")
    }
    milestones = [Milestone.model_validate(r) for r in _load(written, 10, "milestones")]
    shares = {Decimal("0.05"), Decimal("0.10")}
    for milestone in milestones:
        amount = payments[milestone.milestone_id].amount
        assert milestone.penalty is not None
        assert milestone.penalty / amount in shares
    last = milestones[-1]
    assert last.bonus is not None
    assert last.bonus / payments[last.milestone_id].amount in shares
    assert all(m.bonus is None for m in milestones[:-1])
    others = sum((payments[m.milestone_id].amount for m in milestones[:-1]), Decimal(0))
    assert payments[last.milestone_id].amount == contract.contract_value - others


def test_rate_lookup_for_a_role_missing_from_the_rate_card_raises(
    generated: GeneratedProgram,
) -> None:
    with pytest.raises(KeyError, match="Astronaut"):
        cost_rate(generated.finance.rate_card, "Astronaut", generated.calendar.start)


def test_planned_value_of_a_work_item_without_estimate_is_empty() -> None:
    plan = replace(_plan("10", 1, 3), estimate_hours=None)
    assert planned_value_entries(plan, Decimal(100), lambda _week: Decimal(40)) == ()


def _base(seed: int = 7) -> tuple[Any, ProgramCalendar, tuple[WorkItemPlan, ...]]:
    rng = _rng(seed)
    calendar = ProgramCalendar.from_clock(CLOCK)
    structure = build_structure(calendar, rng)
    return structure, calendar, plan_work_items(structure, calendar, rng)


def test_injected_rate_card_gives_the_same_finance_as_drawing_it() -> None:
    structure, calendar, plans = _base()
    rng = _rng(99)
    drawn = plan_finance(structure, calendar, plans, plan_milestones(calendar), rng)
    rng = _rng(99)
    rate_card = draw_rate_card(rng, calendar.start)
    injected = plan_finance(
        structure, calendar, plans, plan_milestones(calendar), rng, rate_card=rate_card
    )
    assert injected == drawn


def test_missing_estimate_adds_no_planned_value_and_no_budget_hours() -> None:
    structure, calendar, plans = _base()
    target = plans[5]
    changed = tuple(replace(p, estimate_hours=None) if p is target else p for p in plans)
    finance = plan_finance(structure, calendar, changed, plan_milestones(calendar), _rng(1))
    assert all(e.work_item_id != target.work_item_id for e in finance.planned_value)
    budget = next(b for b in finance.workstream_budgets if b.workstream_id == target.workstream_id)
    expected_hours = sum(
        (
            p.estimate_hours
            for p in changed
            if p.workstream_id == target.workstream_id and p.estimate_hours is not None
        ),
        Decimal(0),
    )
    assert budget.budget_hours == expected_hours
    assert all(d.work_item_id != target.work_item_id for d in finance.contingency_drawdowns)


def test_planted_overrun_gets_a_linked_drawdown_in_its_finish_week() -> None:
    structure, calendar, plans = _base()
    target = next(
        p
        for p in plans
        if p.actual_end_week == p.baseline_end_week <= 8 and p.owner_role == "ERP Developer"
    )
    assert target.estimate_hours is not None
    extra = WeeklyHours(week=target.actual_end_week, person_id="P-999", hours=Decimal(30))
    overrun = replace(target, logged_hours=(*target.logged_hours, extra))
    changed = tuple(overrun if p is target else p for p in plans)
    finance = plan_finance(
        structure,
        calendar,
        changed,
        plan_milestones(calendar),
        _rng(1),
        overrun_ids=frozenset({target.work_item_id}),
    )
    linked = [d for d in finance.contingency_drawdowns if d.work_item_id == target.work_item_id]
    assert len(linked) == 1
    logged = sum((entry.hours for entry in overrun.logged_hours), Decimal(0))
    rate = cost_rate(finance.rate_card, target.owner_role, calendar.start)
    assert linked[0].week == target.actual_end_week
    assert linked[0].amount == ((logged - target.estimate_hours) * rate).quantize(CENT)
    without = plan_finance(structure, calendar, changed, plan_milestones(calendar), _rng(1))
    assert all(d.work_item_id != target.work_item_id for d in without.contingency_drawdowns)


def test_planned_value_never_goes_negative_when_shares_round_up() -> None:
    # Total 1 x 0.03 = 0.03 over weights 1:1:0. Rounding each share alone gives 0.02 + 0.02
    # and a last week of -0.01; cumulative rounding gives 0.02, 0.01 and 0.00.
    weights = {1: Decimal(1), 2: Decimal(1), 3: Decimal(0)}
    entries = planned_value_entries(_plan("1", 1, 3), Decimal("0.03"), weights.__getitem__)
    assert [e.planned_value for e in entries] == [Decimal("0.02"), Decimal("0.01"), Decimal(0)]
