"""RAID context: Assumptions and Dependencies, planned once and rendered per week."""

from __future__ import annotations

import random
from datetime import UTC, date, datetime, time

from delivery_contracts.context import AssumptionStatus, DependencyProviderType, DependencyStatus
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.generator import DEFAULT_START_DATE, GeneratedProgram, build_program
from mcp_delivery_data.milestones import MilestonePlan
from mcp_delivery_data.raid import (
    CRITICAL_TABLES_ASSUMPTION_ID,
    DEPENDENCY_SPECS,
    RESOLVE_LEAD_WEEKS,
    AssumptionPlan,
    DependencyPlan,
    milestone_for,
    plan_assumptions,
    plan_dependencies,
    render_assumption,
    render_dependency,
)
from mcp_delivery_data.work_items import is_known

CALENDAR = ProgramCalendar(date(2026, 3, 2))
WEEKS = range(1, 11)


def _rng(seed: int = 7) -> random.Random:
    """Return a seeded random source; reproducible test data, not cryptography."""
    return random.Random(seed)  # noqa: S311


def _program() -> GeneratedProgram:
    clock = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
    return build_program(7, clock, _rng())


def test_assumption_history_lists_weeks_one_to_n() -> None:
    plan = AssumptionPlan("ASM-02", "Key users are released for UAT", "UAT Coordinator", 3)
    for week in WEEKS:
        record = render_assumption(plan, week)
        assert [entry.week for entry in record.status_by_week] == list(range(1, week + 1))
    statuses = [e.status for e in render_assumption(plan, 4).status_by_week]
    assert statuses == [
        AssumptionStatus.OPEN,
        AssumptionStatus.OPEN,
        AssumptionStatus.VALIDATED,
        AssumptionStatus.VALIDATED,
    ]


def test_assumption_without_validation_week_stays_open() -> None:
    plan = AssumptionPlan("ASM-01", "All critical tables ready", "Data Migration Specialist", None)
    statuses = {e.status for e in render_assumption(plan, 10).status_by_week}
    assert statuses == {AssumptionStatus.OPEN}


def test_eight_assumptions_baseline_open_then_validated() -> None:
    plans = plan_assumptions(_rng(), 5)
    assert [p.assumption_id for p in plans] == [f"ASM-{n:02d}" for n in range(1, 9)]
    critical = plans[0]
    assert critical.assumption_id == CRITICAL_TABLES_ASSUMPTION_ID
    assert "14 critical Master Data tables" in critical.description
    assert critical.validated_week == 5
    assert plan_assumptions(_rng(), None)[0].validated_week is None
    for plan in plans[1:]:
        assert plan.validated_week is not None
        assert 2 <= plan.validated_week <= 10
        statuses = [e.status for e in render_assumption(plan, 10).status_by_week]
        assert AssumptionStatus.INVALIDATED not in statuses
        assert statuses == sorted(statuses, key=lambda s: s is AssumptionStatus.VALIDATED)


def test_dependency_is_open_until_resolved() -> None:
    plan = DependencyPlan(
        dependency_id="DEP-01",
        description="Client provides an item data extract",
        owner_role="Data Migration Specialist",
        provider_type=DependencyProviderType.CLIENT,
        needed_by=CALENDAR.friday(5),
        resolved_week=4,
        work_item_ids=("INT-101",),
        milestone_id="MS-03",
    )
    statuses = [render_dependency(plan, week).status for week in (3, 4, 5)]
    assert statuses == [DependencyStatus.OPEN, DependencyStatus.RESOLVED, DependencyStatus.RESOLVED]
    record = render_dependency(plan, 3)
    assert record.needed_by == date(2026, 4, 3)
    assert record.work_item_ids == ("INT-101",)
    assert record.milestone_id == "MS-03"


def test_milestone_is_the_first_with_baseline_on_or_after_needed_by() -> None:
    milestones = (
        MilestonePlan("MS-01", "Design", CALENDAR.friday(2)),
        MilestonePlan("MS-02", "Build", CALENDAR.friday(4)),
    )
    assert milestone_for(CALENDAR.friday(2), milestones) == "MS-01"
    assert milestone_for(CALENDAR.friday(3), milestones) == "MS-02"
    assert milestone_for(CALENDAR.friday(5), milestones) is None


def test_ten_dependencies_planned_from_the_program() -> None:
    program = _program()
    plans = plan_dependencies(
        program.calendar, program.work_item_plans, program.milestone_plans, _rng(99)
    )
    assert [p.dependency_id for p in plans] == [f"DEP-{n:02d}" for n in range(1, 11)]
    assert {p.provider_type for p in plans} == set(DependencyProviderType)
    week_one = {p.work_item_id: p.workstream_id for p in program.work_item_plans if is_known(p, 1)}
    fridays = {program.calendar.friday(w): w for w in WEEKS}
    baselines = {m.milestone_id: m.baseline_date for m in program.milestone_plans}
    for plan, spec in zip(plans, DEPENDENCY_SPECS, strict=True):
        assert 1 <= len(plan.work_item_ids) <= 2
        assert set(plan.work_item_ids) <= set(week_one)
        assert {week_one[i] for i in plan.work_item_ids} == {spec.workstream_id}
        needed_week = fridays[plan.needed_by]
        assert needed_week - RESOLVE_LEAD_WEEKS <= plan.resolved_week <= needed_week
        assert plan.milestone_id is not None
        assert baselines[plan.milestone_id] >= plan.needed_by
        chosen = baselines[plan.milestone_id]
        assert not [d for d in baselines.values() if plan.needed_by <= d < chosen]


def test_assumption_is_invalidated_from_its_week() -> None:
    plan = AssumptionPlan(
        "ASM-01", "All critical tables ready", "Data Migration Specialist", None, invalidated_week=7
    )
    statuses = [e.status for e in render_assumption(plan, 8).status_by_week]
    assert statuses == [AssumptionStatus.OPEN] * 6 + [AssumptionStatus.INVALIDATED] * 2


def test_dependency_is_blocked_from_its_week_until_resolved() -> None:
    plan = DependencyPlan(
        dependency_id="DEP-01",
        description="Client provides an item data extract",
        owner_role="Data Migration Specialist",
        provider_type=DependencyProviderType.CLIENT,
        needed_by=CALENDAR.friday(7),
        resolved_week=11,
        work_item_ids=("INT-101",),
        milestone_id="MS-05",
        blocked_week=4,
    )
    statuses = [render_dependency(plan, week).status for week in (3, 4, 10)]
    assert statuses == [DependencyStatus.OPEN, DependencyStatus.BLOCKED, DependencyStatus.BLOCKED]
