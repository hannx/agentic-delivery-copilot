"""SL-1 Bank Gateway overrun (Integrations): overtime on three Bank Gateway Work Items.

The lead is the critical-path Integrations Work Item active in the start week (or, if none
of those has work, the next one to start that has); two Integration Developer Work Items
active in the next two weeks are the others. From the start week the Integration Developers
present that week book overtime on them, on top of their staffed hours. The overtime is sized
by code (:func:`size_overtime`) once the rate card is known: the lead ends at 1.5 times its
Estimate or more, the three together at twice their Estimates or more, and
Integrations Actual Cost / Planned Value to date is at least 1.20 at the end of start+1.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from decimal import ROUND_CEILING, Decimal

from delivery_contracts.finance import ContingencyDrawdown, RateCardEntry
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.finance import cost_rate, planned_value_of
from mcp_delivery_data.storylines.editing import (
    PlanBook,
    StorylinePlantingError,
    choose,
    logged_total,
)
from mcp_delivery_data.structure import PROGRAM_WEEKS, WORKING_DAYS, ProgramStructure
from mcp_delivery_data.work_items import TENTH, WorkItemPlan, is_known

STORYLINE_ID = "SL-1"
NAME = "Bank Gateway overrun (Integrations)"
WORKSTREAM_ID = "WS-INT"
START_WEEKS = (2, 4)
DEVELOPER_ROLE = "Integration Developer"
TITLES = (
    "Build the Bank Gateway payment file interface",
    "Build the Bank Gateway payment status callback",
    "Build the Bank Gateway reconciliation feed",
)
"""Titles of the lead and the two other Bank Gateway Work Items."""
LEAD_BURN = Decimal("1.5")
"""The lead Work Item ends at this multiple of its Estimate or more."""
TOTAL_BURN = Decimal(2)
"""The three Work Items together end at this multiple of their Estimates or more."""
TARGET_BURN = Decimal("1.20")
"""Integrations Actual Cost / Planned Value at the end of start+1, at least."""
MIN_OVERRUN = Decimal(1)
"""Each Bank Gateway Work Item ends at least this many hours above its Estimate."""
SIZING_MARGIN = Decimal("0.005")
"""Sized slightly above the target, so cent rounding of the figures cannot undercut it."""


@dataclass(frozen=True)
class BankGateway:
    """Where SL-1 is planted: its start week and its three Bank Gateway Work Items."""

    start_week: int
    lead_id: str
    other_ids: tuple[str, str]

    @property
    def work_item_ids(self) -> tuple[str, str, str]:
        """The lead Work Item, then the other two."""
        return (self.lead_id, *self.other_ids)

    def remap(self, id_map: Mapping[str, str]) -> BankGateway:
        """Return the same storyline with renumbered Work Item IDs."""
        first, second = self.other_ids
        return replace(
            self, lead_id=id_map[self.lead_id], other_ids=(id_map[first], id_map[second])
        )


def plant_bank_gateway(book: PlanBook, rng: random.Random, used: set[str]) -> BankGateway:
    """Draw the start week, pick the three Work Items and give them Bank Gateway titles."""
    start = rng.randint(*START_WEEKS)
    lead = _choose_lead(book, rng, start)
    used.add(lead.work_item_id)
    others: list[str] = []
    for week in (start + 1, start + 2):
        candidates = [
            p
            for p in book.active(week)
            if p.workstream_id == WORKSTREAM_ID
            and p.owner_role == DEVELOPER_ROLE
            and not p.on_critical_path
            and p.work_item_id not in used
            and _has_work(p)
        ]
        starting = [p for p in candidates if p.start_week == week]
        chosen = choose(
            rng,
            sorted(starting or candidates, key=lambda p: p.work_item_id),
            f"{STORYLINE_ID} Work Item active in week {week}",
        )
        used.add(chosen.work_item_id)
        others.append(chosen.work_item_id)
    for work_item_id, title in zip((lead.work_item_id, *others), TITLES, strict=True):
        book.put(replace(book[work_item_id], title=title))
    return BankGateway(start, lead.work_item_id, (others[0], others[1]))


def _choose_lead(book: PlanBook, rng: random.Random, start: int) -> WorkItemPlan:
    """Draw the lead among critical Integrations Work Items active in the start week.

    If none of them has work, take the first (by start week, then ID) critical Integrations
    Work Item starting after the start week that has work, with no extra draw, so seeds with
    a candidate in the start week keep the same draws.

    Raises:
        StorylinePlantingError: If no critical Integrations Work Item with work is left.
    """
    active = [
        p
        for p in book.active(start)
        if p.workstream_id == WORKSTREAM_ID and p.on_critical_path and _has_work(p)
    ]
    if active:
        return choose(rng, active, f"{STORYLINE_ID} lead Work Item")
    later = sorted(
        (
            p
            for p in book
            if p.workstream_id == WORKSTREAM_ID
            and p.on_critical_path
            and p.start_week > start
            and _has_work(p)
        ),
        key=lambda p: (p.start_week, p.work_item_id),
    )
    if not later:
        msg = f"cannot plant {STORYLINE_ID} lead Work Item: no critical Work Item with work"
        raise StorylinePlantingError(msg)
    return later[0]


def _has_work(plan: WorkItemPlan) -> bool:
    """A Work Item with a non-zero Estimate and hours logged on it."""
    return bool(plan.estimate_hours) and logged_total(plan) > 0


def _overtime_weeks(plan: WorkItemPlan, first: int) -> tuple[int, ...]:
    """Weeks the Work Item is in progress from ``first`` on, within the Program."""
    return tuple(
        week
        for week in range(max(first, plan.start_week), plan.actual_end_week + 1)
        if week <= PROGRAM_WEEKS
    )


def _per_person(amount: Decimal, people: int) -> Decimal:
    """Split hours evenly over people, rounded up to tenths each."""
    return (amount / people).quantize(TENTH, rounding=ROUND_CEILING)


def _estimate(plan: WorkItemPlan) -> Decimal:
    if plan.estimate_hours is None:
        msg = f"{plan.work_item_id} needs an Estimate to be sized"
        raise StorylinePlantingError(msg)
    return plan.estimate_hours


def _burn_targets(plans: Mapping[str, WorkItemPlan], bank: BankGateway) -> dict[str, Decimal]:
    """Overtime hours per Work Item that meet the lead and the total burn targets."""
    lead = plans[bank.lead_id]
    overtime = dict.fromkeys(bank.work_item_ids, Decimal(0))
    overtime[bank.lead_id] = max(Decimal(0), LEAD_BURN * _estimate(lead) - logged_total(lead))
    items = [plans[i] for i in bank.work_item_ids]
    short = (
        TOTAL_BURN * sum((_estimate(p) for p in items), Decimal(0))
        - sum((logged_total(p) for p in items), Decimal(0))
        - overtime[bank.lead_id]
    )
    if short > 0:
        for work_item_id in bank.other_ids:
            overtime[work_item_id] = short / len(bank.other_ids)
    for work_item_id in bank.work_item_ids:
        plan = plans[work_item_id]
        above = _estimate(plan) - logged_total(plan) + MIN_OVERRUN
        overtime[work_item_id] = max(overtime[work_item_id], above)
    return overtime


def check_overruns_covered(bank: BankGateway, drawdowns: Iterable[ContingencyDrawdown]) -> None:
    """Check each Bank Gateway Work Item's overrun is covered by a linked drawdown.

    Raises:
        StorylinePlantingError: If one has no linked drawdown.
    """
    linked = {d.work_item_id for d in drawdowns}
    if missing := [i for i in bank.work_item_ids if i not in linked]:
        msg = f"{STORYLINE_ID} overruns without a linked drawdown: {', '.join(missing)}"
        raise StorylinePlantingError(msg)


def _integrations_burn(
    plans: Iterable[WorkItemPlan],
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    rate_card: tuple[RateCardEntry, ...],
    week: int,
) -> tuple[Decimal, Decimal]:
    """Integrations Actual Cost and Planned Value to the end of ``week``, unrounded."""
    plans = tuple(p for p in plans if p.workstream_id == WORKSTREAM_ID)
    known = {p.work_item_id for p in plans if is_known(p, week)}
    planned = sum(
        (
            e.planned_value
            for e in planned_value_of(structure, calendar, plans, rate_card)
            if e.work_item_id in known and e.week <= week
        ),
        Decimal(0),
    )
    actual = sum(
        (
            entry.hours * cost_rate(rate_card, p.owner_role, calendar.week_start(entry.week))
            for p in plans
            for entry in p.logged_hours
            if entry.week <= week
        ),
        Decimal(0),
    )
    return actual, planned


def size_overtime(
    plans: Sequence[WorkItemPlan],
    bank: BankGateway,
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    rate_card: tuple[RateCardEntry, ...],
) -> tuple[WorkItemPlan, ...]:
    """Add the Integration Developers' overtime on the Bank Gateway Work Items.

    Each Work Item's overtime is spread evenly over its weeks from its first overtime week
    (the start week for the lead, then start+1 and start+2) and over the developers present
    that week, one entry per week and person; a week with no developer present is skipped.
    If Integrations burn at the end of start+1 is still below the target, the missing cost
    is added as more overtime, split evenly over the Bank Gateway weeks up to start+1.

    Raises:
        StorylinePlantingError: If there is no Integration Developer, or a Bank Gateway Work
            Item has no week with a developer present.
    """
    book = PlanBook(plans)
    present = _present_developers(structure)
    firsts = dict(zip(bank.work_item_ids, (0, 1, 2), strict=True))
    weeks: dict[str, tuple[int, ...]] = {}
    for work_item_id, offset in firsts.items():
        in_progress = _overtime_weeks(book[work_item_id], bank.start_week + offset)
        weeks[work_item_id] = tuple(w for w in in_progress if present[w])
        if in_progress and not weeks[work_item_id]:
            msg = f"cannot plant {STORYLINE_ID}: no developer present to book {work_item_id}"
            raise StorylinePlantingError(msg)
    for work_item_id, hours in _burn_targets({i: book[i] for i in weeks}, bank).items():
        _book_overtime(book, present, work_item_id, weeks[work_item_id], hours)
    check_week = bank.start_week + 1
    actual, planned = _integrations_burn(book, structure, calendar, rate_card, check_week)
    missing = (TARGET_BURN + SIZING_MARGIN) * planned - actual
    if missing > 0:
        early = [(i, w) for i in bank.work_item_ids for w in weeks[i] if w <= check_week]
        if not early:
            msg = f"cannot plant {STORYLINE_ID}: no overtime week up to week {check_week}"
            raise StorylinePlantingError(msg)
        for work_item_id, week in early:
            rate = cost_rate(rate_card, book[work_item_id].owner_role, calendar.week_start(week))
            hours = missing / len(early) / rate
            _book_overtime(book, present, work_item_id, (week,), hours)
    return tuple(book)


def _present_developers(structure: ProgramStructure) -> dict[int, tuple[str, ...]]:
    """The Integration Developers present at least one day, per Program week.

    Raises:
        StorylinePlantingError: If Integrations has no Integration Developer.
    """
    developers = sorted(
        p.person_id
        for p in structure.people
        if p.role == DEVELOPER_ROLE and structure.workstream_of[p.person_id] == WORKSTREAM_ID
    )
    if not developers:
        msg = f"cannot plant {STORYLINE_ID}: {WORKSTREAM_ID} has no {DEVELOPER_ROLE}"
        raise StorylinePlantingError(msg)
    absent = {(r.person_id, r.week) for r in structure.staffing if r.absence_days >= WORKING_DAYS}
    return {
        week: tuple(d for d in developers if (d, week) not in absent)
        for week in range(1, PROGRAM_WEEKS + 1)
    }


def _book_overtime(
    book: PlanBook,
    present: Mapping[int, Sequence[str]],
    work_item_id: str,
    weeks: Sequence[int],
    hours: Decimal,
) -> None:
    """Book ``hours`` of overtime on a Work Item, evenly over weeks and present developers."""
    if hours <= 0 or not weeks:
        return
    for week in weeks:
        developers = present[week]
        each = _per_person(hours / len(weeks), len(developers))
        for person_id in developers:
            book.give(work_item_id, person_id, week, each)
