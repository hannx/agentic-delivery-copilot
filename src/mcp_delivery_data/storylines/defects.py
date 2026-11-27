"""FR-2 data defects, planted once each at a known place, as valid records.

- A duplicate: a new Work Item copying an existing one's title (case and spacing changed)
  and acceptance criteria, in the same Workstream.
- A Work Item with no Estimate.
- A Work Item created with its due date already past.
- Hours booked on a Work Item after it was closed.
- Hours on the wrong Work Item: one person's full week booked on an open Work Item of
  another Workstream, while their own Work Items get none that week.

The unlinked contingency drawdown is planted by the finance plan (Story 1.4). Defects are
planted in Supply Chain, Testing and (for the wrong-Workstream hours) Finance, away from the
Integrations storylines, and late enough not to move any Workstream's burn noticeably.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal

from delivery_contracts.work_items import WorkItemType
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.storylines.editing import (
    PlanBook,
    StorylinePlantingError,
    choose,
    estimate_from,
    is_bug,
    logged_total,
)
from mcp_delivery_data.structure import CLIENT_ROLES, PROGRAM_WEEKS, ProgramStructure
from mcp_delivery_data.work_items import (
    SUBJECTS,
    VERBS,
    WorkItemPlan,
    status_path,
    workstream_prefix,
)

DEFECT_WORKSTREAMS = ("WS-SCM", "WS-TST")
WRONG_HOURS_WORKSTREAMS = ("WS-FIN", "WS-SCM", "WS-TST")
DUPLICATE_WEEKS = (3, 8)
MISSING_ESTIMATE_WEEKS = (5, 8)
DUE_PAST_WEEKS = (4, 9)
WRONG_HOURS_WEEKS = (6, 9)
"""Ranges (inclusive) of the week each defect is planted in."""
DUPLICATE_SHARE = Decimal("0.25")
DUE_PAST_SHARE = Decimal("0.3")
"""Share of the owner's week spent on the duplicate and on the past-due Work Item."""
AFTER_CLOSE_HOURS = Decimal(3)
DUPLICATE_HOUR = 11
DUE_PAST_WEEKDAY, DUE_PAST_HOUR = 1, 10


@dataclass(frozen=True)
class PlantedDefects:
    """The Work Items of each planted defect."""

    duplicate_ids: tuple[str, str]
    missing_estimate_id: str
    due_past_id: str
    hours_after_close_id: str
    wrong_hours_id: str
    wrong_hours_person_id: str

    def remap(self, id_map: Mapping[str, str]) -> PlantedDefects:
        """Return the same defects with renumbered Work Item IDs."""
        original, duplicate = self.duplicate_ids
        return replace(
            self,
            duplicate_ids=(id_map[original], id_map[duplicate]),
            missing_estimate_id=id_map[self.missing_estimate_id],
            due_past_id=id_map[self.due_past_id],
            hours_after_close_id=id_map[self.hours_after_close_id],
            wrong_hours_id=id_map[self.wrong_hours_id],
        )


def _plain(plan: WorkItemPlan, used: set[str], workstreams: tuple[str, ...]) -> bool:
    """An ordinary background Work Item: not critical, not a Bug, not used by a storyline."""
    return (
        plan.workstream_id in workstreams
        and not plan.on_critical_path
        and not is_bug(plan)
        and plan.work_item_id not in used
    )


def _pick(rng: random.Random, plans: list[WorkItemPlan], what: str) -> WorkItemPlan:
    return choose(rng, sorted(plans, key=lambda p: p.work_item_id), what)


def _moved(moved: Decimal, what: str) -> None:
    if moved <= 0:
        msg = f"cannot plant {what}: no hours could be moved"
        raise StorylinePlantingError(msg)


def plant_defects(
    book: PlanBook,
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    rng: random.Random,
    used: set[str],
) -> PlantedDefects:
    """Plant each FR-2 defect once, drawing where from the seeded random source."""
    duplicate = _plant_duplicate(book, calendar, rng, used)
    missing = _pick(
        rng,
        [
            p
            for p in book
            if _plain(p, used, DEFECT_WORKSTREAMS)
            and MISSING_ESTIMATE_WEEKS[0] <= p.start_week <= MISSING_ESTIMATE_WEEKS[1]
            and p.actual_end_week <= PROGRAM_WEEKS
        ],
        "the missing-Estimate defect",
    )
    book.put(replace(missing, estimate_hours=None))
    used.add(missing.work_item_id)
    due_past = _plant_due_past(book, structure, calendar, rng, used)
    after_close = _plant_hours_after_close(book, rng, used)
    wrong, person = _plant_wrong_hours(book, structure, rng, used)
    return PlantedDefects(duplicate, missing.work_item_id, due_past, after_close, wrong, person)


def _plant_duplicate(
    book: PlanBook, calendar: ProgramCalendar, rng: random.Random, used: set[str]
) -> tuple[str, str]:
    original = _pick(
        rng,
        [
            p
            for p in book
            if _plain(p, used, DEFECT_WORKSTREAMS)
            and DUPLICATE_WEEKS[0] <= p.start_week <= DUPLICATE_WEEKS[1]
            and " (part" not in p.title
            and book.movable(p.owner_id, p.start_week, keep=(*used, p.work_item_id))
        ],
        "the duplicate defect",
    )
    verb, rest = original.title.split(" ", 1)
    week = original.start_week
    copy = replace(
        original,
        title=f"{verb.lower()}  {rest}",
        estimate_hours=Decimal(0),
        logged_hours=(),
        created_at=calendar.at(week, 0, DUPLICATE_HOUR),
        status_history=status_path(calendar, calendar.at(week, 0, DUPLICATE_HOUR), week, week),
        baseline_end_week=week,
        actual_end_week=week,
    )
    copy_id = book.add(copy)
    used.update((original.work_item_id, copy_id))
    share = book.hours_of(original.owner_id, week) * DUPLICATE_SHARE
    moved = book.move(original.owner_id, week, share, copy_id, keep=used)
    book.put(replace(book[copy_id], estimate_hours=estimate_from(moved, "the duplicate defect")))
    return original.work_item_id, copy_id


def _plant_due_past(
    book: PlanBook,
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    rng: random.Random,
    used: set[str],
) -> str:
    """A Work Item created on Tuesday of week w whose baseline (week w-1) is already past."""
    week = rng.randint(*DUE_PAST_WEEKS)
    owners = sorted(
        p.person_id
        for p in structure.people
        if structure.workstream_of[p.person_id] in DEFECT_WORKSTREAMS
        and p.role not in CLIENT_ROLES
        and book.movable(p.person_id, week, keep=used)
    )
    owner_id = choose(rng, owners, "the due-date-past defect")
    owner = next(p for p in structure.people if p.person_id == owner_id)
    workstream_id = structure.workstream_of[owner_id]
    subject = rng.choice(SUBJECTS[workstream_id])
    created = calendar.at(week, DUE_PAST_WEEKDAY, DUE_PAST_HOUR)
    draft = WorkItemPlan(
        work_item_id="",
        workstream_id=workstream_id,
        title=book.unique_title(
            workstream_id, f"{VERBS[WorkItemType.TASK][2]} {subject} for the design review"
        ),
        type=WorkItemType.TASK,
        severity=None,
        owner_role=owner.role,
        owner_id=owner_id,
        estimate_hours=Decimal(0),
        logged_hours=(),
        status_history=status_path(calendar, created, week - 1, week),
        created_at=created,
        start_week=week - 1,
        baseline_end_week=week - 1,
        actual_end_week=week,
        acceptance_criteria=(f"The {subject} is ready for the design review",),
        requirement_links=(f"REQ-{workstream_prefix(workstream_id)}-059",),
        on_critical_path=False,
        calendar=calendar,
        slip_known_week=PROGRAM_WEEKS + 1,
    )
    work_item_id = book.add(draft)
    used.add(work_item_id)
    share = book.hours_of(owner_id, week) * DUE_PAST_SHARE
    moved = book.move(owner_id, week, share, work_item_id, keep=used)
    estimate = estimate_from(moved, "the due-date-past defect")
    book.put(replace(book[work_item_id], estimate_hours=estimate))
    return work_item_id


def _plant_hours_after_close(book: PlanBook, rng: random.Random, used: set[str]) -> str:
    """Three hours logged the week after an on-time Work Item was closed."""
    closed = _pick(
        rng,
        [
            p
            for p in book
            if _plain(p, used, DEFECT_WORKSTREAMS)
            and p.actual_end_week == p.baseline_end_week < PROGRAM_WEEKS
            and p.estimate_hours is not None
            and logged_total(p) <= p.estimate_hours
            and book.movable(p.owner_id, p.actual_end_week + 1, keep=(*used, p.work_item_id))
        ],
        "the hours-after-close defect",
    )
    used.add(closed.work_item_id)
    moved = book.move(
        closed.owner_id,
        closed.actual_end_week + 1,
        AFTER_CLOSE_HOURS,
        closed.work_item_id,
        keep=used,
    )
    _moved(moved, "the hours-after-close defect")
    return closed.work_item_id


def _plant_wrong_hours(
    book: PlanBook, structure: ProgramStructure, rng: random.Random, used: set[str]
) -> tuple[str, str]:
    """One person's whole week moved onto an open Work Item of another Workstream."""
    week = rng.randint(*WRONG_HOURS_WEEKS)
    people = sorted(
        p.person_id
        for p in structure.people
        if structure.workstream_of[p.person_id] in WRONG_HOURS_WORKSTREAMS
        and book.hours_of(p.person_id, week) > 0
        and not any(
            plan.work_item_id in used
            for plan in book
            for entry in plan.logged_hours
            if entry.person_id == p.person_id and entry.week == week
        )
    )
    person_id = choose(rng, people, "the wrong-Work-Item hours defect")
    home = structure.workstream_of[person_id]
    others = tuple(ws for ws in WRONG_HOURS_WORKSTREAMS if ws != home)
    target = _pick(
        rng,
        [p for p in book.active(week) if _plain(p, used, others) and p.logged_hours],
        "the wrong-Work-Item hours defect",
    )
    used.add(target.work_item_id)
    moved = book.move(
        person_id, week, book.hours_of(person_id, week), target.work_item_id, keep=used
    )
    _moved(moved, "the wrong-Work-Item hours defect")
    return target.work_item_id, person_id
