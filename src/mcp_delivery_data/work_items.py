"""Work Item plans: each person's Work Items for the whole Program, and their weekly views.

A plan holds the full truth about a Work Item (its real end week, every status change and
every week's hours). :func:`render` turns a plan into the :class:`WorkItem` record as it was
known at the end of a given week, so a snapshot never shows the future.
"""

from __future__ import annotations

import random
from collections.abc import Iterator
from dataclasses import dataclass, replace
from datetime import date, datetime, timedelta
from decimal import ROUND_HALF_UP, Decimal

from delivery_contracts.program import StaffingRecord
from delivery_contracts.work_items import (
    StatusChange,
    WeeklyHours,
    WorkItem,
    WorkItemSeverity,
    WorkItemStatus,
    WorkItemType,
)
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.structure import (
    HOURS_PER_WEEK,
    PROGRAM_WEEKS,
    WORKSTREAMS,
    ProgramStructure,
    WorkstreamSpec,
    capacity_hours,
)

LANES_PER_PERSON = 2
"""Work Items each person works on side by side in any week."""
DURATIONS_WEEKS = (1, 2)
SLIP_WEEKS = (0, 1, 2)
SLIP_WEIGHTS = (92, 6, 2)
"""Background slips: about 8% of ordinary Work Items run late (owner-approved for Story 1.6)."""
SHARE_TENTHS = (4, 6)
"""Range (in tenths) of a week's hours that go to the first lane; the rest go to the second."""
TENTH = Decimal("0.1")
LANE_SHARE = Decimal("0.5")
"""Expected share of a week's capacity spent on one lane; the basis of each Estimate."""
REQUIREMENT_RANGE = (1, 60)
ID_FIRST_NUMBER = 100
ID_LAST_NUMBER = 999
"""IDs stay three digits, so sorting by ID string matches numeric order."""

KICKOFF_HOUR = 8
START_HOUR = 9
REVIEW_WEEKDAY, REVIEW_HOUR = 3, 10
DONE_WEEKDAY, DONE_HOUR = 4, 16
CREATE_WEEKDAYS = (0, 4)
CREATE_HOURS = (9, 16)

TYPES = (WorkItemType.STORY, WorkItemType.TASK, WorkItemType.BUG, WorkItemType.FEATURE)
TYPE_WEIGHTS = (50, 35, 10, 5)
VERBS: dict[WorkItemType, tuple[str, ...]] = {
    WorkItemType.STORY: ("Configure", "Design", "Build", "Document"),
    WorkItemType.TASK: ("Review", "Update", "Validate", "Prepare"),
    WorkItemType.BUG: ("Fix defect in",),
    WorkItemType.FEATURE: ("Deliver",),
}
SUBJECTS: dict[str, tuple[str, ...]] = {
    "WS-FIN": (
        "general ledger mapping",
        "chart of accounts",
        "accounts payable workflow",
        "accounts receivable dunning",
        "fixed asset register",
        "period-end close",
        "tax code setup",
        "bank reconciliation",
        "cost centre hierarchy",
        "financial reporting pack",
    ),
    "WS-SCM": (
        "purchase order approval",
        "goods receipt process",
        "warehouse bin layout",
        "inventory valuation",
        "supplier master",
        "sales order flow",
        "demand forecast import",
        "transfer order process",
        "stock count procedure",
        "shipping label output",
    ),
    "WS-INT": (
        "bank statement interface",
        "supplier portal API",
        "EDI order inbound",
        "payroll export",
        "CRM customer sync",
        "warehouse scanner interface",
        "tax engine connector",
        "master data migration load",
        "event bus topic",
        "integration monitoring",
    ),
    "WS-TST": (
        "finance end-to-end scenarios",
        "supply chain regression pack",
        "integration smoke tests",
        "UAT script library",
        "performance test plan",
        "test data set",
        "defect triage routine",
        "cutover rehearsal checks",
        "security test cases",
        "UAT sign-off pack",
    ),
}


@dataclass(frozen=True)
class WorkItemPlan:
    """The full life of one Work Item, from which each week's view is rendered."""

    work_item_id: str
    workstream_id: str
    title: str
    type: WorkItemType
    severity: WorkItemSeverity | None
    owner_role: str
    owner_id: str
    estimate_hours: Decimal | None
    logged_hours: tuple[WeeklyHours, ...]
    status_history: tuple[StatusChange, ...]
    created_at: datetime
    start_week: int
    baseline_end_week: int
    actual_end_week: int
    acceptance_criteria: tuple[str, ...]
    requirement_links: tuple[str, ...]
    on_critical_path: bool
    calendar: ProgramCalendar
    description: str | None = None
    description_week: int | None = None
    """First week the description is shown (``None``: from creation)."""
    slip_known_week: int | None = None
    """Week from which the slip is visible (``None``: from the baseline end week)."""

    @property
    def baseline_start(self) -> date:
        """Monday of the planned start week."""
        return self.calendar.week_start(self.start_week)

    @property
    def baseline_due(self) -> date:
        """Friday of the planned end week."""
        return self.calendar.friday(self.baseline_end_week)

    @property
    def actual_due(self) -> date:
        """Friday of the week the Work Item really ends."""
        return self.calendar.friday(self.actual_end_week)


def is_known(plan: WorkItemPlan, week: int) -> bool:
    """Say whether the Work Item exists by the end of ``week``."""
    return plan.created_at < plan.calendar.week_end(week)


def slip_known_at(plan: WorkItemPlan, week: int) -> timedelta:
    """Return the slip visible at the end of ``week``.

    The slip shows from ``slip_known_week`` when it is set (an early re-plan), otherwise from
    the baseline end week, when the Work Item misses its date.
    """
    known_from = plan.baseline_end_week if plan.slip_known_week is None else plan.slip_known_week
    if week < known_from:
        return timedelta(0)
    return plan.actual_due - plan.baseline_due


def current_due_at(plan: WorkItemPlan, week: int) -> date:
    """Return the due date as re-planned by the end of ``week``."""
    return plan.baseline_due + slip_known_at(plan, week)


def render(plan: WorkItemPlan, week: int) -> WorkItem:
    """Return the Work Item as known at the end of ``week``.

    Raises:
        ValueError: If the Work Item was not yet created by the end of ``week``.
    """
    if not is_known(plan, week):
        msg = f"{plan.work_item_id} is not known in week {week}"
        raise ValueError(msg)
    week_end = plan.calendar.week_end(week)
    return WorkItem(
        work_item_id=plan.work_item_id,
        workstream_id=plan.workstream_id,
        title=plan.title,
        type=plan.type,
        severity=plan.severity,
        owner_role=plan.owner_role,
        owner_id=plan.owner_id,
        estimate_hours=plan.estimate_hours,
        logged_hours=tuple(entry for entry in plan.logged_hours if entry.week <= week),
        status_history=tuple(c for c in plan.status_history if c.changed_at < week_end),
        created_at=plan.created_at,
        baseline_start=plan.baseline_start,
        baseline_due=plan.baseline_due,
        current_start=plan.baseline_start,
        current_due=current_due_at(plan, week),
        acceptance_criteria=plan.acceptance_criteria,
        requirement_links=plan.requirement_links,
        dependency_ids=(),
        on_critical_path=plan.on_critical_path,
        description=_description_at(plan, week),
    )


def _description_at(plan: WorkItemPlan, week: int) -> str | None:
    """Return the description if it is known by the end of ``week``."""
    if plan.description_week is not None and week < plan.description_week:
        return None
    return plan.description


def plan_work_items(
    structure: ProgramStructure, calendar: ProgramCalendar, rng: random.Random
) -> tuple[WorkItemPlan, ...]:
    """Plan every person's Work Items so their hours fill each week's staffed capacity.

    Each person works two lanes of back-to-back Work Items covering weeks 1-10. Each
    Workstream Lead's first lane is the Workstream's critical path, which never slips here
    (controlled slips are planted by storylines in Story 1.6).
    """
    capacity = {(r.week, r.person_id): r for r in structure.staffing}
    roles = {person.person_id: person.role for person in structure.people}
    leads = {spec.workstream_id: _lead_of(structure, spec) for spec in WORKSTREAMS}
    drafts: list[WorkItemPlan] = []
    for person in structure.people:
        workstream_id = structure.workstream_of[person.person_id]
        lanes = [
            list(
                _lane(
                    rng,
                    calendar,
                    _Owner(person.person_id, roles[person.person_id], workstream_id),
                    capacity,
                    critical=lane == 0 and leads[workstream_id] == person.person_id,
                )
            )
            for lane in range(LANES_PER_PERSON)
        ]
        drafts.extend(_with_hours(rng, lanes, capacity, person.person_id))
    return _number(rng, drafts)


@dataclass(frozen=True)
class _Owner:
    person_id: str
    role: str
    workstream_id: str


def _lead_of(structure: ProgramStructure, spec: WorkstreamSpec) -> str:
    """Return the first person staffed on the Workstream, its lead."""
    return next(p for p, ws in structure.workstream_of.items() if ws == spec.workstream_id)


@dataclass(frozen=True)
class _Content:
    """Descriptive fields of a Work Item, drawn once when it is planned."""

    title: str
    type: WorkItemType
    severity: WorkItemSeverity | None
    estimate_hours: Decimal
    acceptance_criteria: tuple[str, ...]
    requirement_links: tuple[str, ...]


def _lane(
    rng: random.Random,
    calendar: ProgramCalendar,
    owner: _Owner,
    staffing: dict[tuple[int, str], StaffingRecord],
    *,
    critical: bool,
) -> Iterator[WorkItemPlan]:
    """Yield back-to-back Work Items (without IDs or hours) covering weeks 1-10."""
    start = 1
    while start <= PROGRAM_WEEKS:
        baseline_end = start + rng.choice(DURATIONS_WEEKS) - 1
        slip = 0 if critical else rng.choices(SLIP_WEEKS, weights=SLIP_WEIGHTS)[0]
        actual_end = baseline_end + slip
        created_at = _created_at(rng, calendar, start)
        estimate = _estimate(staffing, owner.person_id, start, baseline_end)
        content = _content(rng, owner, estimate)
        yield WorkItemPlan(
            work_item_id="",
            workstream_id=owner.workstream_id,
            title=content.title,
            type=content.type,
            severity=content.severity,
            owner_role=owner.role,
            owner_id=owner.person_id,
            estimate_hours=content.estimate_hours,
            logged_hours=(),
            status_history=status_path(calendar, created_at, start, actual_end),
            created_at=created_at,
            start_week=start,
            baseline_end_week=baseline_end,
            actual_end_week=actual_end,
            acceptance_criteria=content.acceptance_criteria,
            requirement_links=content.requirement_links,
            on_critical_path=critical,
            calendar=calendar,
        )
        start = actual_end + 1


def _created_at(rng: random.Random, calendar: ProgramCalendar, start: int) -> datetime:
    """Week-1 items exist at kickoff; later items are created during the week before."""
    if start == 1:
        return calendar.at(1, 0, KICKOFF_HOUR)
    return calendar.at(start - 1, rng.randint(*CREATE_WEEKDAYS), rng.randint(*CREATE_HOURS))


def status_path(
    calendar: ProgramCalendar, created_at: datetime, start: int, end: int
) -> tuple[StatusChange, ...]:
    """To Do, In Progress, then In Review and Done in the end week if it is in the Program."""
    started = max(created_at, calendar.at(start, 0, START_HOUR))
    history = [
        StatusChange(status=WorkItemStatus.TO_DO, changed_at=created_at),
        StatusChange(status=WorkItemStatus.IN_PROGRESS, changed_at=started),
    ]
    if end <= PROGRAM_WEEKS:
        history += [
            StatusChange(
                status=WorkItemStatus.IN_REVIEW,
                changed_at=calendar.at(end, REVIEW_WEEKDAY, REVIEW_HOUR),
            ),
            StatusChange(
                status=WorkItemStatus.DONE, changed_at=calendar.at(end, DONE_WEEKDAY, DONE_HOUR)
            ),
        ]
    return tuple(history)


def _estimate(
    staffing: dict[tuple[int, str], StaffingRecord], person_id: str, start: int, end: int
) -> Decimal:
    """Estimate a Work Item as half the owner's staffed capacity in each baseline week.

    Weeks after the Program count at the owner's last allocation with no absence. The sum
    is rounded once, to whole hours.
    """
    total = Decimal(0)
    for week in range(start, end + 1):
        if week <= PROGRAM_WEEKS:
            total += capacity_hours(staffing[week, person_id]) * LANE_SHARE
        else:
            total += HOURS_PER_WEEK * staffing[PROGRAM_WEEKS, person_id].allocation * LANE_SHARE
    return total.quantize(Decimal(1), rounding=ROUND_HALF_UP)


def _content(rng: random.Random, owner: _Owner, estimate: Decimal) -> _Content:
    """Draw the descriptive fields of a Work Item with the given Estimate."""
    item_type = rng.choices(TYPES, weights=TYPE_WEIGHTS)[0]
    subject = rng.choice(SUBJECTS[owner.workstream_id])
    severity = rng.choice(tuple(WorkItemSeverity)) if item_type is WorkItemType.BUG else None
    requirement = rng.randint(*REQUIREMENT_RANGE)
    return _Content(
        title=f"{rng.choice(VERBS[item_type])} {subject}",
        type=item_type,
        severity=severity,
        estimate_hours=estimate,
        acceptance_criteria=(
            f"The {subject} works for the agreed scenarios",
            f"The {subject} is reviewed by the {owner.role}",
        ),
        requirement_links=(f"REQ-{workstream_prefix(owner.workstream_id)}-{requirement:03d}",),
    )


def workstream_prefix(workstream_id: str) -> str:
    """Return the Work Item ID prefix of a Workstream."""
    return next(spec.prefix for spec in WORKSTREAMS if spec.workstream_id == workstream_id)


def _with_hours(
    rng: random.Random,
    lanes: list[list[WorkItemPlan]],
    staffing: dict[tuple[int, str], StaffingRecord],
    person_id: str,
) -> list[WorkItemPlan]:
    """Split each week's staffed capacity between the person's two active Work Items.

    Hours are split in tenths of an hour, so the two shares add up exactly to capacity.
    """
    hours: dict[tuple[int, int], list[WeeklyHours]] = {}
    for week in range(1, PROGRAM_WEEKS + 1):
        tenths = int(capacity_hours(staffing[week, person_id]) / TENTH)
        first = tenths * rng.randint(*SHARE_TENTHS) // 10
        for lane_no, share in enumerate((first, tenths - first)):
            if share:
                index = _active_index(lanes[lane_no], week)
                entry = WeeklyHours(week=week, person_id=person_id, hours=share * TENTH)
                hours.setdefault((lane_no, index), []).append(entry)
    return [
        replace(plan, logged_hours=tuple(hours.get((lane_no, index), ())))
        for lane_no, lane in enumerate(lanes)
        for index, plan in enumerate(lane)
    ]


def _active_index(lane: list[WorkItemPlan], week: int) -> int:
    """Return the position of the lane's Work Item that is in progress in ``week``."""
    return next(i for i, plan in enumerate(lane) if plan.start_week <= week <= plan.actual_end_week)


def _number(rng: random.Random, drafts: list[WorkItemPlan]) -> tuple[WorkItemPlan, ...]:
    """Give Work Items IDs ``<prefix>-<n>`` in creation order, from a seeded offset.

    A title used again in the same Workstream gets `` (part N)``, so no two Work Items of
    a Workstream look like duplicates.
    """
    numbered: list[WorkItemPlan] = []
    for spec in WORKSTREAMS:
        items = sorted(
            (plan for plan in drafts if plan.workstream_id == spec.workstream_id),
            key=lambda plan: plan.created_at,
        )
        offset = rng.randint(ID_FIRST_NUMBER, ID_LAST_NUMBER - len(items) + 1)
        seen: dict[str, int] = {}
        for n, plan in enumerate(items):
            seen[plan.title] = seen.get(plan.title, 0) + 1
            part = seen[plan.title]
            title = plan.title if part == 1 else f"{plan.title} (part {part})"
            numbered.append(replace(plan, work_item_id=f"{spec.prefix}-{offset + n}", title=title))
    return tuple(numbered)
