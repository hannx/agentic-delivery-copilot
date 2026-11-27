"""SL-5 Item Master risk to Mock Cutover.

A critical-path Integrations Work Item loads the Item Master for Mock Cutover in weeks 8-10.
From the start week, cleansing stops for the SKUs that block the most UAT scenarios (the
Follow-up answer's Pareto set), so the Item Master stalls. One week later DEP-01 (the client's
cleansed legacy item data extract, needed by the load) turns Blocked. Two weeks after that the
load is re-planned to week 12, past the Mock Cutover date: Mock Cutover is forecast late.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import Decimal

from delivery_contracts.context import UatScenario
from delivery_contracts.work_items import WorkItemType
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.master_data import SkuPlan
from mcp_delivery_data.raid import DependencyPlan
from mcp_delivery_data.storylines.editing import PlanBook, StorylinePlantingError, estimate_from
from mcp_delivery_data.structure import PROGRAM_WEEKS, ProgramStructure
from mcp_delivery_data.work_items import KICKOFF_HOUR, WorkItemPlan, status_path

STORYLINE_ID = "SL-5"
NAME = "Item Master risk to Mock Cutover"
WORKSTREAM_ID = "WS-INT"
START_WEEKS = (3, 5)
OWNER_ROLE = "Data Migration Specialist"
DEPENDENCY_ID = "DEP-01"
MILESTONE_ID = "MS-05"
LOAD_TITLE = "Load Item Master data for Mock Cutover"
LOAD_START_WEEK = 8
LOAD_ACTUAL_END_WEEK = 12
"""The load is planned for weeks 8-10 and really ends in week 12, after the Program."""
REPLAN_AFTER = 3
BLOCKED_AFTER = 1
"""Weeks after the start week in which DEP-01 turns Blocked and the load is re-planned."""
NEEDED_BY_WEEK = 7
LOAD_SHARE = Decimal("0.5")
"""Share of the owner's week spent on the load."""
MIN_STALLED_SKUS = 5
NEVER = PROGRAM_WEEKS + 1
"""A week after the Program: what is planned for it never happens in the data."""


@dataclass(frozen=True)
class ItemMasterRisk:
    """Where SL-5 is planted: its start week, the load Work Item, DEP-01 and Mock Cutover."""

    start_week: int
    load_work_item_id: str
    dependency_id: str = DEPENDENCY_ID
    milestone_id: str = MILESTONE_ID

    @property
    def replan_week(self) -> int:
        """The week the load is re-planned past the Mock Cutover date, as planted."""
        return self.start_week + REPLAN_AFTER

    def remap(self, id_map: Mapping[str, str]) -> ItemMasterRisk:
        """Return the same storyline with the renumbered Work Item ID."""
        return replace(self, load_work_item_id=id_map[self.load_work_item_id])


def plant_load_item(
    book: PlanBook,
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    rng: random.Random,
    used: set[str],
) -> ItemMasterRisk:
    """Draw the start week and add the Item Master load Work Item, created at kickoff."""
    start = rng.randint(*START_WEEKS)
    owners = [
        p
        for p in structure.people
        if p.role == OWNER_ROLE and structure.workstream_of[p.person_id] == WORKSTREAM_ID
    ]
    if not owners:
        msg = f"cannot plant the {STORYLINE_ID} load: no {OWNER_ROLE} in {WORKSTREAM_ID}"
        raise StorylinePlantingError(msg)
    owner = owners[0]
    created = calendar.at(1, 0, KICKOFF_HOUR)
    draft = WorkItemPlan(
        work_item_id="",
        workstream_id=WORKSTREAM_ID,
        title=book.unique_title(WORKSTREAM_ID, LOAD_TITLE),
        type=WorkItemType.TASK,
        severity=None,
        owner_role=owner.role,
        owner_id=owner.person_id,
        estimate_hours=Decimal(0),
        logged_hours=(),
        status_history=status_path(calendar, created, LOAD_START_WEEK, LOAD_ACTUAL_END_WEEK),
        created_at=created,
        start_week=LOAD_START_WEEK,
        baseline_end_week=PROGRAM_WEEKS,
        actual_end_week=LOAD_ACTUAL_END_WEEK,
        acceptance_criteria=(
            "All cleansed Item Master SKUs are loaded into the new ERP",
            "The load reconciles with the legacy item data extract",
        ),
        requirement_links=("REQ-INT-058",),
        on_critical_path=True,
        calendar=calendar,
        slip_known_week=start + REPLAN_AFTER,
    )
    work_item_id = book.add(draft)
    used.add(work_item_id)
    moved = sum(
        (
            book.move(
                owner.person_id,
                week,
                book.hours_of(owner.person_id, week) * LOAD_SHARE,
                work_item_id,
                keep=used,
            )
            for week in range(LOAD_START_WEEK, PROGRAM_WEEKS + 1)
        ),
        Decimal(0),
    )
    estimate = estimate_from(moved, f"the {STORYLINE_ID} Item Master load")
    book.put(replace(book[work_item_id], estimate_hours=estimate))
    return ItemMasterRisk(start, work_item_id)


def stalled_skus(
    skus: Sequence[SkuPlan], scenarios: Iterable[UatScenario], pareto: Sequence[str], start: int
) -> tuple[str, ...]:
    """Return the SKUs whose cleansing stops: the Pareto SKUs not cleansed before ``start``.

    If fewer than five, the next primary blockers by rank (most scenarios first, ties by ID)
    that are not cleansed before ``start`` are added.
    """
    cleansed_before = {s.sku_id for s in skus if s.cleansed_week < start}
    chosen = [sku_id for sku_id in pareto if sku_id not in cleansed_before]
    counts = Counter(s.primary_blocking_sku_id for s in scenarios if s.primary_blocking_sku_id)
    ranked = [sku_id for sku_id, _ in sorted(counts.items(), key=lambda p: (-p[1], p[0]))]
    for sku_id in ranked:
        if len(chosen) >= MIN_STALLED_SKUS:
            break
        if sku_id not in cleansed_before and sku_id not in chosen:
            chosen.append(sku_id)
    return tuple(sorted(chosen))


def plant_skus(skus: Iterable[SkuPlan], stalled: Iterable[str], start: int) -> tuple[SkuPlan, ...]:
    """Stop cleansing the stalled SKUs from ``start``.

    They are never cleansed, and those not started before ``start`` never start.
    """
    stop = set(stalled)
    return tuple(
        replace(
            sku,
            start_week=sku.start_week if sku.start_week < start else NEVER,
            cleansed_week=NEVER,
        )
        if sku.sku_id in stop
        else sku
        for sku in skus
    )


def plant_dependency(
    dependencies: Iterable[DependencyPlan], plan: ItemMasterRisk, calendar: ProgramCalendar
) -> tuple[DependencyPlan, ...]:
    """DEP-01 names the load and Mock Cutover, is needed by week 7, Blocked from start+1."""
    return tuple(
        replace(
            d,
            needed_by=calendar.friday(NEEDED_BY_WEEK),
            work_item_ids=(plan.load_work_item_id,),
            milestone_id=plan.milestone_id,
            blocked_week=plan.start_week + BLOCKED_AFTER,
            resolved_week=NEVER,
        )
        if d.dependency_id == plan.dependency_id
        else d
        for d in dependencies
    )
