"""Planted storylines and defects as the rendered snapshots show them (seed 42, then others)."""

from __future__ import annotations

import random
from collections import defaultdict
from datetime import UTC, datetime, time
from decimal import Decimal

import pytest

from delivery_contracts.answer_key import DataDefectType
from delivery_contracts.context import (
    AssumptionStatus,
    CleansingStatus,
    DependencyStatus,
    ReadinessStatus,
    UatScenario,
)
from delivery_contracts.work_items import WorkItemSeverity, WorkItemStatus, WorkItemType
from mcp_delivery_data.answer_key_writer import build_answer_key
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.detection import week_of, workstream_burn
from mcp_delivery_data.finance_figures import expected_finance
from mcp_delivery_data.generator import (
    DEFAULT_START_DATE,
    GeneratedProgram,
    build_program,
    snapshot,
)
from mcp_delivery_data.master_data import SkuPlan
from mcp_delivery_data.storylines.editing import (
    StorylinePlantingError,
    logged_total,
    normalised_title,
)
from mcp_delivery_data.storylines.item_master import stalled_skus
from mcp_delivery_data.structure import WORKING_DAYS

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
WEEKS = range(1, 11)
SEEDS = (42, 1, 7, 99)


def _build(seed: int) -> GeneratedProgram:
    # Seeded, reproducible test data; not cryptography.
    return build_program(seed, CLOCK, random.Random(seed))  # noqa: S311


@pytest.fixture(scope="module", params=SEEDS)
def program(request: pytest.FixtureRequest) -> GeneratedProgram:
    seed: int = request.param
    return _build(seed)


def test_storyline_start_weeks_are_within_the_script_ranges(program: GeneratedProgram) -> None:
    plan = program.storylines
    assert 2 <= plan.bank_gateway.start_week <= 4
    assert 2 <= plan.master_data.start_week <= 3
    assert 4 <= plan.scope_creep.start_week <= 6
    assert 4 <= plan.finance_bugs.start_week <= 6
    assert 3 <= plan.item_master.start_week <= 5
    assert 4 <= plan.tax_api.start_week <= 7


def test_bank_gateway_burn(program: GeneratedProgram) -> None:
    bank = program.storylines.bank_gateway
    plans = {p.work_item_id: p for p in program.work_item_plans}
    lead = plans[bank.lead_id]
    assert lead.on_critical_path
    assert lead.workstream_id == "WS-INT"
    assert lead.start_week <= bank.start_week <= lead.actual_end_week
    assert all("Bank Gateway" in plans[i].title for i in bank.work_item_ids)
    assert lead.estimate_hours is not None
    assert logged_total(lead) >= Decimal("1.5") * lead.estimate_hours
    estimates = sum((plans[i].estimate_hours or Decimal(0) for i in bank.work_item_ids), Decimal(0))
    logged = sum((logged_total(plans[i]) for i in bank.work_item_ids), Decimal(0))
    assert logged >= 2 * estimates
    for work_item_id in bank.work_item_ids:
        plan = plans[work_item_id]
        assert plan.estimate_hours
        assert logged_total(plan) > plan.estimate_hours
    figures = expected_finance(program, bank.start_week + 1)
    burn = workstream_burn(figures, "WS-INT")
    assert burn is not None
    assert burn >= Decimal("1.20")


def test_bank_gateway_overruns_are_covered_by_linked_drawdowns(program: GeneratedProgram) -> None:
    bank = program.storylines.bank_gateway
    plans = {p.work_item_id: p for p in program.work_item_plans}
    linked = {d.work_item_id: d for d in program.finance.contingency_drawdowns}
    for work_item_id in bank.work_item_ids:
        plan = plans[work_item_id]
        if plan.actual_end_week <= 10:
            assert linked[work_item_id].week == plan.actual_end_week


def test_hours_equal_capacity_except_planted_overtime(program: GeneratedProgram) -> None:
    """Every person books exactly their staffed capacity, except Bank Gateway overtime.

    Hours moved onto planted Work Items (including the wrong-Workstream week) stay within
    the person's week, so only the developers' Bank Gateway weeks can exceed capacity.
    """
    capacity: dict[tuple[str, int], Decimal] = {}
    for record in program.structure.staffing:
        capacity[record.person_id, record.week] = (
            Decimal(40) * record.allocation * (5 - record.absence_days) / 5
        )
    bank = set(program.storylines.bank_gateway.work_item_ids)
    booked: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    on_bank: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    for plan in program.work_item_plans:
        for entry in plan.logged_hours:
            booked[entry.person_id, entry.week] += entry.hours
            if plan.work_item_id in bank:
                on_bank[entry.person_id, entry.week] += entry.hours
    developers = {
        p.person_id for p in program.structure.people if p.role == "Integration Developer"
    }
    over = {key for key, hours in capacity.items() if booked[key] != hours}
    assert over
    for key in over:
        assert key[0] in developers, key
        assert capacity[key] < booked[key] <= capacity[key] + on_bank[key], key


def test_master_data_six_of_fourteen_ready_and_asm_01(program: GeneratedProgram) -> None:
    start = program.storylines.master_data.start_week
    for week in (start + 1, 6):
        tables = snapshot(program, week).context.master_data_tables
        ready = [t for t in tables if t.critical and t.readiness_status is ReadinessStatus.READY]
        assert len(ready) == 6, week
    asm = next(a for a in snapshot(program, 10).context.assumptions if a.assumption_id == "ASM-01")
    statuses = [entry.status for entry in asm.status_by_week]
    assert statuses == [AssumptionStatus.OPEN] * 6 + [AssumptionStatus.INVALIDATED] * 4


def test_scope_creep_reopens_the_reporting_pack(program: GeneratedProgram) -> None:
    scope = program.storylines.scope_creep
    before = snapshot(program, scope.start_week - 1)
    item = next(i for i in before.work_items if i.work_item_id == scope.work_item_id)
    assert item.status_history[-1].status is WorkItemStatus.DONE
    assert item.description is None
    after = snapshot(program, scope.start_week)
    item = next(i for i in after.work_items if i.work_item_id == scope.work_item_id)
    assert WorkItemStatus.REOPENED in [c.status for c in item.status_history]
    assert item.description is not None
    for report in ("cash forecast", "intercompany balances", "margin by product"):
        assert report in item.description
        assert not any(report in criterion for criterion in item.acceptance_criteria)
    assert any(entry.week == scope.start_week for entry in item.logged_hours)


def test_finance_bugs_twelve_open_ten_cosmetic(program: GeneratedProgram) -> None:
    bugs = program.storylines.finance_bugs
    detection = bugs.start_week + 1
    planted = {*bugs.cosmetic_ids, *bugs.real_ids}
    assert len(bugs.cosmetic_ids) == 10
    assert len(bugs.real_ids) == 2
    for week in range(bugs.start_week, bugs.last_week + 1):
        view = snapshot(program, week)
        open_bugs = {
            i.work_item_id
            for i in view.work_items
            if i.workstream_id == "WS-FIN"
            and i.type is WorkItemType.BUG
            and i.status_history[-1].status is not WorkItemStatus.DONE
        }
        assert open_bugs <= planted, week
        if week == detection:
            assert open_bugs == planted
    final = {i.work_item_id: i for i in snapshot(program, 10).work_items}
    for work_item_id in bugs.cosmetic_ids:
        item = final[work_item_id]
        assert item.severity is WorkItemSeverity.LOW
        assert item.description is not None
        assert item.description.startswith("Cosmetic:")
        assert "invoice print form" in item.title.lower()
    for work_item_id in bugs.real_ids:
        assert final[work_item_id].severity is WorkItemSeverity.HIGH


def test_item_master_risk(program: GeneratedProgram) -> None:
    risk = program.storylines.item_master
    blocked_week = risk.start_week + 1
    for week in WEEKS:
        view = snapshot(program, week)
        dep = next(d for d in view.context.dependencies if d.dependency_id == "DEP-01")
        assert dep.work_item_ids == (risk.load_work_item_id,)
        assert dep.milestone_id == "MS-05"
        expected = DependencyStatus.BLOCKED if week >= blocked_week else DependencyStatus.OPEN
        assert dep.status is expected, week
        mock = next(m for m in view.milestones if m.milestone_id == "MS-05")
        assert mock.name == "Mock Cutover"
        assert (mock.forecast_date > mock.baseline_date) == (week >= risk.replan_week), week
    load = next(p for p in program.work_item_plans if p.work_item_id == risk.load_work_item_id)
    assert load.on_critical_path
    assert load.owner_role == "Data Migration Specialist"
    figures = expected_finance(program, risk.replan_week)
    assert figures.penalty_exposure > 0
    assert figures.bonus_at_risk > 0
    assert expected_finance(program, risk.replan_week - 1).penalty_exposure == 0


def test_item_master_stalls_on_the_pareto_skus(program: GeneratedProgram) -> None:
    view = snapshot(program, 10)
    item_master = next(t for t in view.context.master_data_tables if t.table_id == "MD-01")
    assert item_master.readiness_status is not ReadinessStatus.READY
    uncleansed = [s for s in view.context.skus if s.cleansing_status.value != "Cleansed"]
    assert len(uncleansed) >= 5


def test_pareto_skus_not_cleansed_before_the_start_stay_uncleansed(
    program: GeneratedProgram,
) -> None:
    start = program.storylines.item_master.start_week
    before = {s.sku_id: s.cleansing_status for s in snapshot(program, start - 1).context.skus}
    pareto = program.context.follow_up.pareto_sku_ids
    stalled = [sku_id for sku_id in pareto if before[sku_id] is not CleansingStatus.CLEANSED]
    assert stalled
    for week in range(start, 11):
        statuses = {s.sku_id: s.cleansing_status for s in snapshot(program, week).context.skus}
        assert all(statuses[sku_id] is not CleansingStatus.CLEANSED for sku_id in stalled), week


def _scenario(number: int, primary: str) -> UatScenario:
    return UatScenario(
        scenario_id=f"UAT-{number:03d}",
        title=f"Scenario {number}",
        blocking_sku_ids=(primary,),
        primary_blocking_sku_id=primary,
    )


def test_stalled_skus_add_the_next_primary_blockers_when_too_few() -> None:
    # Primary counts: A 5, B 4, C 3, D 2, E 2, F 1, G 1. Pareto {A, B}; A cleansed before week 4.
    counts = {"SKU-A": 5, "SKU-B": 4, "SKU-C": 3, "SKU-D": 2, "SKU-E": 2, "SKU-F": 1, "SKU-G": 1}
    scenarios = [
        _scenario(n, sku_id)
        for n, sku_id in enumerate(
            (sku_id for sku_id, count in counts.items() for _ in range(count)), start=1
        )
    ]
    skus = [SkuPlan(sku_id, "Steel bracket, small", 1, 6) for sku_id in counts]
    skus[0] = SkuPlan("SKU-A", "Steel bracket, small", 1, 3)
    skus[3] = SkuPlan("SKU-D", "Steel bracket, small", 1, 2)
    # B from the Pareto set, then C, E, F, G by rank (A and D were cleansed before week 4).
    assert stalled_skus(skus, scenarios, ("SKU-A", "SKU-B"), 4) == (
        "SKU-B",
        "SKU-C",
        "SKU-E",
        "SKU-F",
        "SKU-G",
    )


def test_tax_connector_is_blocked_by_the_client(program: GeneratedProgram) -> None:
    tax = program.storylines.tax_api
    plan = next(p for p in program.work_item_plans if p.work_item_id == tax.work_item_id)
    assert plan.workstream_id == "WS-INT"
    assert plan.actual_end_week >= tax.start_week + 2
    view = snapshot(program, tax.start_week)
    item = next(i for i in view.work_items if i.work_item_id == tax.work_item_id)
    assert item.status_history[-1].status is WorkItemStatus.BLOCKED
    assert item.description is not None
    assert "e-signature certificate" in item.description
    assert tax.certificate_expiry in item.description
    before = snapshot(program, tax.start_week - 1)
    earlier = next(i for i in before.work_items if i.work_item_id == tax.work_item_id)
    assert earlier.description is None
    after = snapshot(program, tax.start_week + 1)
    item = next(i for i in after.work_items if i.work_item_id == tax.work_item_id)
    assert item.status_history[-1].status is not WorkItemStatus.BLOCKED


def test_planted_defects_are_in_the_data(program: GeneratedProgram) -> None:
    defects = program.storylines.defects
    final = {i.work_item_id: i for i in snapshot(program, 10).work_items}
    original, copy = (final[i] for i in defects.duplicate_ids)
    assert original.workstream_id == copy.workstream_id
    assert original.title != copy.title
    assert normalised_title(original.title) == normalised_title(copy.title)
    assert original.acceptance_criteria == copy.acceptance_criteria
    assert final[defects.missing_estimate_id].estimate_hours is None
    past = final[defects.due_past_id]
    assert past.current_due < past.created_at.date()
    closed = final[defects.hours_after_close_id]
    assert closed.status_history[-1].status is WorkItemStatus.DONE
    done_week = week_of(program.calendar.start, closed.status_history[-1].changed_at)
    assert any(entry.week > done_week and entry.hours > 0 for entry in closed.logged_hours)
    wrong = final[defects.wrong_hours_id]
    staffed = program.structure.workstream_of[defects.wrong_hours_person_id]
    assert staffed != wrong.workstream_id
    assert any(e.person_id == defects.wrong_hours_person_id for e in wrong.logged_hours)


def test_ids_stay_three_digits_in_creation_order(program: GeneratedProgram) -> None:
    by_workstream: dict[str, list[datetime]] = defaultdict(list)
    for plan in sorted(program.work_item_plans, key=lambda p: p.work_item_id):
        prefix, number = plan.work_item_id.split("-")
        assert len(number) == 3
        by_workstream[prefix].append(plan.created_at)
    for created in by_workstream.values():
        assert created == sorted(created)


@pytest.mark.parametrize("seed", range(40))
def test_every_storyline_and_defect_is_planted_and_detected(seed: int) -> None:
    program = _build(seed)
    key = build_answer_key(program)
    assert [s.storyline_id for s in key.storylines] == [f"SL-{n}" for n in range(1, 7)]
    assert all(s.start_week <= s.detection_week for s in key.storylines)
    defects = program.storylines.defects
    found = {(d.defect_type, d.work_item_ids) for d in key.weeks[-1].data_defects}
    planted = {
        (DataDefectType.DUPLICATE, tuple(sorted(defects.duplicate_ids))),
        (DataDefectType.MISSING_ESTIMATE, (defects.missing_estimate_id,)),
        (DataDefectType.DUE_DATE_PAST_AT_CREATION, (defects.due_past_id,)),
        (DataDefectType.HOURS_AFTER_CLOSE, (defects.hours_after_close_id,)),
        (DataDefectType.HOURS_ON_WRONG_WORK_ITEM, (defects.wrong_hours_id,)),
    }
    assert planted <= found
    assert any(
        d.defect_type is DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN
        for d in key.weeks[-1].data_defects
    )
    final, said = key.weeks[-1], program.transcripts
    anchors = [
        *(s.anchors for s in final.signals),
        *(i.anchors for i in final.issues),
        *(c.anchors for c in final.cr_candidates),
    ]
    anchored = {u for a in anchors for u in a.utterance_ids}
    assert {
        *said.scope_creep_phrase_ids,
        said.tax_quote_id,
        said.contradiction_id,
        *said.injection_ids,
    } <= anchored
    assert said.tax_decoy_id not in anchored
    tax = next(s for s in key.storylines if s.storyline_id == "SL-6")
    assert tax.detection_week == tax.start_week


# Seeds that could not be generated, or broke a storyline script, before the planting fix:
# 43 duplicate owner absent, 88 due-past owner absent, 133 and 1462 SL-1 lead with no hours,
# 198 SL-1 overtime for an absent developer, 67/94/111/151 SL-3 with an absent owner.
PREVIOUSLY_FAILING = (43, 88, 133, 1462, 67, 94, 111, 151, 198)
SWEEP_SEEDS = range(1500)
SAMPLE_SEEDS = range(0, 1500, 25)
"""Every 25th sweep seed, checked against the scripts in the default (fast) run."""


def _fully_absent(program: GeneratedProgram) -> set[tuple[str, int]]:
    return {
        (r.person_id, r.week) for r in program.structure.staffing if r.absence_days >= WORKING_DAYS
    }


def _overtime_for_absent(program: GeneratedProgram) -> list[tuple[str, str, int]]:
    """Bank Gateway hours booked by a person in a week they are absent all week."""
    absent = _fully_absent(program)
    bank = set(program.storylines.bank_gateway.work_item_ids)
    return [
        (plan.work_item_id, entry.person_id, entry.week)
        for plan in program.work_item_plans
        if plan.work_item_id in bank
        for entry in plan.logged_hours
        if (entry.person_id, entry.week) in absent and entry.hours > 0
    ]


def _scope_creep_weeks_without_hours(program: GeneratedProgram) -> list[int]:
    scope = program.storylines.scope_creep
    plan = next(p for p in program.work_item_plans if p.work_item_id == scope.work_item_id)
    hours: dict[int, Decimal] = defaultdict(Decimal)
    for entry in plan.logged_hours:
        hours[entry.week] += entry.hours
    return [w for w in (scope.start_week, scope.start_week + 1) if hours[w] <= 0]


def _check_scripts(program: GeneratedProgram) -> None:
    """The storyline-script properties the planting fix must keep, on any seed."""
    key = build_answer_key(program)
    assert all(s.start_week <= s.detection_week for s in key.storylines)
    bank = program.storylines.bank_gateway
    sl1 = next(s for s in key.storylines if s.storyline_id == "SL-1")
    assert 2 <= bank.start_week <= 4
    assert sl1.start_week == bank.start_week
    assert sl1.detection_week <= bank.start_week + 2
    plans = {p.work_item_id: p for p in program.work_item_plans}
    lead = plans[bank.lead_id]
    assert lead.on_critical_path
    assert lead.workstream_id == "WS-INT"
    assert lead.estimate_hours is not None
    assert logged_total(lead) >= Decimal("1.5") * lead.estimate_hours
    estimates = sum((plans[i].estimate_hours or Decimal(0) for i in bank.work_item_ids), Decimal(0))
    logged = sum((logged_total(plans[i]) for i in bank.work_item_ids), Decimal(0))
    assert logged >= 2 * estimates
    assert _overtime_for_absent(program) == []
    assert _scope_creep_weeks_without_hours(program) == []


@pytest.mark.parametrize("seed", PREVIOUSLY_FAILING)
def test_previously_failing_seeds_generate_and_keep_the_scripts(seed: int) -> None:
    _check_scripts(_build(seed))


@pytest.mark.parametrize("seed", SAMPLE_SEEDS)
def test_sampled_seeds_keep_the_scripts(seed: int) -> None:
    _check_scripts(_build(seed))


@pytest.mark.parametrize("seed", (133, 1462))
def test_bank_gateway_lead_falls_back_to_the_next_critical_item_with_hours(seed: int) -> None:
    program = _build(seed)
    bank = program.storylines.bank_gateway
    later = [
        p
        for p in program.work_item_plans
        if p.workstream_id == "WS-INT"
        and p.on_critical_path
        and p.start_week > bank.start_week
        and p.estimate_hours
        and logged_total(p) > 0
    ]
    first = min(later, key=lambda p: (p.start_week, p.work_item_id))
    assert bank.lead_id == first.work_item_id
    assert 2 <= bank.start_week <= 4


def test_no_bank_gateway_overtime_for_a_developer_absent_all_week() -> None:
    assert _overtime_for_absent(_build(198)) == []


@pytest.mark.parametrize("seed", (67, 94, 111, 151))
def test_scope_creep_work_item_gets_hours_in_both_weeks(seed: int) -> None:
    assert _scope_creep_weeks_without_hours(_build(seed)) == []


@pytest.mark.slow
def test_every_seed_in_the_sweep_generates_and_keeps_the_scripts() -> None:
    """Every sweep seed generates and passes the same script checks as the sampled seeds."""
    broken: dict[int, str] = {}
    for seed in SWEEP_SEEDS:
        try:
            _check_scripts(_build(seed))
        except (StorylinePlantingError, AssertionError) as error:
            broken[seed] = repr(error)
    assert broken == {}
