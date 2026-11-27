"""Work Item plans and their rendering as known at the end of a week."""

from __future__ import annotations

import random
import re
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from delivery_contracts.work_items import WorkItemSeverity, WorkItemStatus, WorkItemType
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.structure import (
    PROGRAM_WEEKS,
    WORKSTREAMS,
    ProgramStructure,
    build_structure,
    capacity_hours,
)
from mcp_delivery_data.work_items import (
    SLIP_WEIGHTS,
    WorkItemPlan,
    is_known,
    plan_work_items,
    render,
    slip_known_at,
)

CALENDAR = ProgramCalendar(date(2026, 3, 2))
PREFIXES = {spec.workstream_id: spec.prefix for spec in WORKSTREAMS}


def _rng(seed: int) -> random.Random:
    """Return a seeded random source; reproducible test data, not cryptography."""
    return random.Random(seed)  # noqa: S311


@pytest.fixture(scope="module")
def structure() -> ProgramStructure:
    return build_structure(CALENDAR, _rng(7))


@pytest.fixture(scope="module")
def plans(structure: ProgramStructure) -> tuple[WorkItemPlan, ...]:
    return plan_work_items(structure, CALENDAR, _rng(70))


def test_plan_count_is_in_range(plans: tuple[WorkItemPlan, ...]) -> None:
    assert 350 <= len(plans) <= 450


def test_ids_use_the_workstream_prefix_and_are_unique(plans: tuple[WorkItemPlan, ...]) -> None:
    ids = [plan.work_item_id for plan in plans]
    assert len(set(ids)) == len(ids)
    for plan in plans:
        match = re.fullmatch(r"([A-Z]+)-(\d{3})", plan.work_item_id)
        assert match, plan.work_item_id
        assert match.group(1) == PREFIXES[plan.workstream_id]


def test_ids_follow_creation_order_within_a_workstream(plans: tuple[WorkItemPlan, ...]) -> None:
    by_workstream: dict[str, list[WorkItemPlan]] = defaultdict(list)
    for plan in plans:
        by_workstream[plan.workstream_id].append(plan)
    for items in by_workstream.values():
        ordered = sorted(items, key=lambda plan: int(plan.work_item_id.split("-")[1]))
        created = [plan.created_at for plan in ordered]
        assert created == sorted(created)


def test_hours_per_person_and_week_equal_staffed_capacity(
    structure: ProgramStructure, plans: tuple[WorkItemPlan, ...]
) -> None:
    burned: dict[tuple[int, str], Decimal] = defaultdict(Decimal)
    for plan in plans:
        for entry in plan.logged_hours:
            assert entry.person_id == plan.owner_id
            assert entry.hours > 0
            burned[entry.week, entry.person_id] += entry.hours
    for record in structure.staffing:
        assert burned[record.week, record.person_id] == capacity_hours(record), record


def test_every_person_has_work_every_week(
    structure: ProgramStructure, plans: tuple[WorkItemPlan, ...]
) -> None:
    for person in structure.people:
        for week in range(1, PROGRAM_WEEKS + 1):
            active = [
                plan
                for plan in plans
                if plan.owner_id == person.person_id
                and plan.start_week <= week <= plan.actual_end_week
            ]
            assert active, (person.person_id, week)


def test_owner_matches_staffing(
    structure: ProgramStructure, plans: tuple[WorkItemPlan, ...]
) -> None:
    roles = {person.person_id: person.role for person in structure.people}
    for plan in plans:
        assert plan.workstream_id == structure.workstream_of[plan.owner_id]
        assert plan.owner_role == roles[plan.owner_id]


def test_status_path(plans: tuple[WorkItemPlan, ...]) -> None:
    for plan in plans:
        statuses = [change.status for change in plan.status_history]
        times = [change.changed_at for change in plan.status_history]
        assert times[0] == plan.created_at
        assert times[1] == max(plan.created_at, CALENDAR.at(plan.start_week, 0, 9))
        if plan.actual_end_week <= PROGRAM_WEEKS:
            assert statuses == [
                WorkItemStatus.TO_DO,
                WorkItemStatus.IN_PROGRESS,
                WorkItemStatus.IN_REVIEW,
                WorkItemStatus.DONE,
            ]
            assert times[2] == CALENDAR.at(plan.actual_end_week, 3, 10)
            assert times[3] == CALENDAR.at(plan.actual_end_week, 4, 16)
        else:
            assert statuses == [WorkItemStatus.TO_DO, WorkItemStatus.IN_PROGRESS]


def test_items_are_created_before_they_start(plans: tuple[WorkItemPlan, ...]) -> None:
    for plan in plans:
        assert plan.created_at <= CALENDAR.at(plan.start_week, 0, 9)
        assert plan.created_at >= CALENDAR.at(1, 0, 0)


def test_some_items_slip_one_or_two_weeks(plans: tuple[WorkItemPlan, ...]) -> None:
    slips = Counter(plan.actual_end_week - plan.baseline_end_week for plan in plans)
    assert set(slips) <= {0, 1, 2}
    assert slips[1] + slips[2] > 0
    assert slips[0] > len(plans) / 2


def test_critical_path_in_every_workstream(plans: tuple[WorkItemPlan, ...]) -> None:
    critical = {plan.workstream_id for plan in plans if plan.on_critical_path}
    assert critical == set(PREFIXES)


def test_bugs_carry_a_severity_and_others_do_not(plans: tuple[WorkItemPlan, ...]) -> None:
    for plan in plans:
        if plan.type is WorkItemType.BUG:
            assert isinstance(plan.severity, WorkItemSeverity)
        else:
            assert plan.severity is None


def _slipped(plans: tuple[WorkItemPlan, ...]) -> WorkItemPlan:
    return next(
        plan
        for plan in plans
        if plan.actual_end_week > plan.baseline_end_week and plan.baseline_end_week < PROGRAM_WEEKS
    )


def test_render_is_only_for_known_items(plans: tuple[WorkItemPlan, ...]) -> None:
    late = next(plan for plan in plans if plan.start_week > 2)
    assert not is_known(late, 1)
    with pytest.raises(ValueError, match="not known"):
        render(late, 1)


@pytest.mark.parametrize("week", range(1, PROGRAM_WEEKS + 1))
def test_render_holds_only_what_was_known(plans: tuple[WorkItemPlan, ...], week: int) -> None:
    week_end = CALENDAR.week_end(week)
    for plan in plans:
        if not is_known(plan, week):
            assert plan.created_at >= week_end
            continue
        item = render(plan, week)
        assert item.created_at < week_end
        assert all(change.changed_at < week_end for change in item.status_history)
        assert all(entry.week <= week for entry in item.logged_hours)
        assert item.dependency_ids == ()


def test_render_moves_current_due_once_the_slip_is_visible(
    plans: tuple[WorkItemPlan, ...],
) -> None:
    plan = _slipped(plans)
    earlier_week = plan.baseline_end_week - 1
    if earlier_week >= 1 and is_known(plan, earlier_week):
        assert render(plan, earlier_week).current_due == plan.baseline_due
    after = render(plan, plan.baseline_end_week)
    assert after.baseline_due == CALENDAR.friday(plan.baseline_end_week)
    assert after.current_due == CALENDAR.friday(plan.actual_end_week)
    assert after.current_start == after.baseline_start == CALENDAR.week_start(plan.start_week)


def test_slip_known_at(plans: tuple[WorkItemPlan, ...]) -> None:
    plan = _slipped(plans)
    weeks = plan.actual_end_week - plan.baseline_end_week
    assert slip_known_at(plan, plan.baseline_end_week - 1) == timedelta(0)
    assert slip_known_at(plan, plan.baseline_end_week) == timedelta(weeks=weeks)


def test_rendered_item_has_all_fields(plans: tuple[WorkItemPlan, ...]) -> None:
    item = render(plans[0], PROGRAM_WEEKS)
    assert item.title.strip()
    assert item.estimate_hours is not None
    assert item.estimate_hours > 0
    assert item.acceptance_criteria
    assert item.requirement_links


def test_same_seed_same_plans(structure: ProgramStructure) -> None:
    first = plan_work_items(structure, CALENDAR, _rng(70))
    second = plan_work_items(structure, CALENDAR, _rng(70))
    assert first == second


def test_critical_path_items_do_not_slip(plans: tuple[WorkItemPlan, ...]) -> None:
    for plan in plans:
        if plan.on_critical_path:
            assert plan.actual_end_week == plan.baseline_end_week


def test_unslipped_items_log_close_to_their_estimate(plans: tuple[WorkItemPlan, ...]) -> None:
    tolerance = Decimal(1)  # rounding to whole and tenth hours shifts totals by under an hour
    for plan in plans:
        if plan.actual_end_week != plan.baseline_end_week or plan.baseline_end_week > PROGRAM_WEEKS:
            continue
        logged = sum((entry.hours for entry in plan.logged_hours), Decimal(0))
        assert plan.estimate_hours is not None
        low = plan.estimate_hours * Decimal("0.8") - tolerance
        high = plan.estimate_hours * Decimal("1.2") + tolerance
        assert low <= logged <= high, plan.work_item_id


def test_estimate_is_half_the_owners_capacity_in_the_baseline_weeks(
    structure: ProgramStructure, plans: tuple[WorkItemPlan, ...]
) -> None:
    staffing = {(r.week, r.person_id): r for r in structure.staffing}
    plan = next(p for p in plans if p.baseline_end_week <= PROGRAM_WEEKS)
    weeks = range(plan.start_week, plan.baseline_end_week + 1)
    expected = sum(
        (
            Decimal(40)
            * staffing[w, plan.owner_id].allocation
            * (5 - staffing[w, plan.owner_id].absence_days)
            / 5
            / 2
            for w in weeks
        ),
        Decimal(0),
    )
    assert plan.estimate_hours is not None
    assert abs(plan.estimate_hours - expected) <= Decimal("0.5")
    assert plan.estimate_hours == plan.estimate_hours.to_integral_value()


def test_titles_are_unique_within_a_workstream(plans: tuple[WorkItemPlan, ...]) -> None:
    by_workstream: dict[str, list[str]] = defaultdict(list)
    for plan in plans:
        by_workstream[plan.workstream_id].append(plan.title)
    for titles in by_workstream.values():
        assert len(set(titles)) == len(titles)
    assert any(" (part 2)" in plan.title for plan in plans)


def test_background_slip_weights_are_owner_approved() -> None:
    assert SLIP_WEIGHTS == (92, 6, 2)


def _slipping_plan(plans: tuple[WorkItemPlan, ...]) -> WorkItemPlan:
    """A plan due in week 4 that really ends in week 6."""
    return replace(plans[0], start_week=3, baseline_end_week=4, actual_end_week=6)


def test_slip_known_week_shows_the_slip_from_that_week(plans: tuple[WorkItemPlan, ...]) -> None:
    plan = replace(_slipping_plan(plans), slip_known_week=2)
    assert slip_known_at(plan, 1) == timedelta(0)
    assert slip_known_at(plan, 2) == timedelta(weeks=2)
    assert render(plan, 2).current_due == CALENDAR.friday(6)


def test_without_slip_known_week_the_slip_shows_at_the_baseline_end(
    plans: tuple[WorkItemPlan, ...],
) -> None:
    plan = _slipping_plan(plans)
    assert plan.slip_known_week is None
    assert slip_known_at(plan, 3) == timedelta(0)
    assert slip_known_at(plan, 4) == timedelta(weeks=2)


def test_description_is_rendered_from_its_week(plans: tuple[WorkItemPlan, ...]) -> None:
    plan = replace(plans[0], description="Waiting for the client", description_week=3)
    assert render(plan, 2).description is None
    assert render(plan, 3).description == "Waiting for the client"
    assert render(replace(plans[0], description="From creation"), 1).description == (
        "From creation"
    )
    assert render(plans[0], 1).description is None


def test_a_plan_without_an_estimate_renders_none(plans: tuple[WorkItemPlan, ...]) -> None:
    assert render(replace(plans[0], estimate_hours=None), 10).estimate_hours is None
