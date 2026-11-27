"""SL-4 Finance: 12 open bugs, 10 of them cosmetic (the Red-status trap, owner decision D1).

Twelve Finance Bugs are logged, six in the start week and six in the next. Ten are Low
severity, about the invoice print form, with descriptions that start "Cosmetic:". Two are
High severity real defects. All twelve are open at the end of start+1 (the detection week);
the ten close the week after, the two real ones two weeks later still. Background Finance Bugs
open in those weeks become Tasks, so the open Finance Bugs are exactly the planted ones.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal

from delivery_contracts.work_items import WorkItemSeverity, WorkItemStatus, WorkItemType
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.storylines.editing import PlanBook, choose, estimate_from, is_bug
from mcp_delivery_data.structure import ProgramStructure
from mcp_delivery_data.work_items import (
    CREATE_HOURS,
    CREATE_WEEKDAYS,
    VERBS,
    WorkItemPlan,
    is_known,
    status_path,
)

STORYLINE_ID = "SL-4"
NAME = "Finance: 12 open bugs, 10 of them cosmetic"
WORKSTREAM_ID = "WS-FIN"
START_WEEKS = (4, 6)
OWNER_ROLES = ("Functional Consultant", "Business Analyst", "ERP Developer")
BUGS_PER_WEEK = 6
COSMETIC_CLOSE_AFTER = 1
REAL_CLOSE_AFTER = 3
"""Weeks after the detection week in which the cosmetic and the real bugs are Done."""
COSMETIC_HOURS = Decimal(2)
REAL_HOURS = Decimal(6)
"""Hours a week the owner spends on an open cosmetic or real bug."""

COSMETIC_BUGS: tuple[tuple[str, str], ...] = (
    ("Invoice print form uses the wrong font in the header", "the header font"),
    ("Invoice print form shows the logo in the wrong position", "the logo position"),
    ("Invoice print form has an outdated footer text", "the footer text"),
    ("Invoice print form line spacing is uneven in the item table", "the item table spacing"),
    ("Invoice print form aligns the currency symbol to the left", "the currency symbol"),
    ("Invoice print form page numbers read 1/1 on single pages", "the page numbers"),
    ("Invoice print form labels the tax line in capitals", "the tax line label"),
    ("Invoice print form address block margin is too narrow", "the address margin"),
    ("Invoice print form prints dates in the wrong format", "the date format"),
    ("Invoice print form bank details font is too small", "the bank details font"),
)
"""Title and the layout detail of the ten cosmetic bugs."""
REAL_BUGS: tuple[tuple[str, str], ...] = (
    (
        "Tax rounding error on credit notes",
        "Credit notes round tax per line instead of per document, so tax totals differ from "
        "the invoice they correct.",
    ),
    (
        "Duplicate posting in bank reconciliation",
        "Matching a bank statement line twice posts the payment twice to the bank account.",
    ),
)
"""Title and description of the two real High-severity bugs."""


@dataclass(frozen=True)
class FinanceBugs:
    """Where SL-4 is planted: its start week and the cosmetic and real bugs."""

    start_week: int
    cosmetic_ids: tuple[str, ...]
    real_ids: tuple[str, ...]

    @property
    def detection_week(self) -> int:
        """The week all twelve bugs are first open together, as planted."""
        return self.start_week + 1

    @property
    def last_week(self) -> int:
        """The week the two real bugs are closed."""
        return self.detection_week + REAL_CLOSE_AFTER

    def remap(self, id_map: Mapping[str, str]) -> FinanceBugs:
        """Return the same storyline with renumbered Work Item IDs."""
        return replace(
            self,
            cosmetic_ids=tuple(id_map[i] for i in self.cosmetic_ids),
            real_ids=tuple(id_map[i] for i in self.real_ids),
        )


def draw_start(rng: random.Random) -> int:
    """Draw the start week of SL-4."""
    return rng.randint(*START_WEEKS)


def plant_finance_bugs(  # noqa: PLR0913 - the shared planting context, passed explicitly
    book: PlanBook,
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    rng: random.Random,
    used: set[str],
    *,
    start: int,
) -> FinanceBugs:
    """Log the twelve bugs, six in the start week and six in the next, in a seeded order."""
    owners = sorted(
        p.person_id
        for p in structure.people
        if p.role in OWNER_ROLES and structure.workstream_of[p.person_id] == WORKSTREAM_ID
    )
    roles = {p.person_id: p.role for p in structure.people}
    bugs = [
        (title, f"Cosmetic: {detail} on the invoice print form.", False)
        for title, detail in COSMETIC_BUGS
    ]
    bugs += [(title, description, True) for title, description in REAL_BUGS]
    rng.shuffle(bugs)
    detection = start + 1
    cosmetic: list[str] = []
    real: list[str] = []
    for index, (title, description, is_real) in enumerate(bugs):
        created_week = start + index // BUGS_PER_WEEK
        close = detection + (REAL_CLOSE_AFTER if is_real else COSMETIC_CLOSE_AFTER)
        working = [
            person_id
            for person_id in owners
            if all(
                book.movable(person_id, week, keep=used)
                for week in range(created_week + 1, close + 1)
            )
        ]
        owner = choose(rng, working, f"{STORYLINE_ID} bug owner")
        created = calendar.at(
            created_week, rng.randint(*CREATE_WEEKDAYS), rng.randint(*CREATE_HOURS)
        )
        draft = WorkItemPlan(
            work_item_id="",
            workstream_id=WORKSTREAM_ID,
            title=book.unique_title(WORKSTREAM_ID, title),
            type=WorkItemType.BUG,
            severity=WorkItemSeverity.HIGH if is_real else WorkItemSeverity.LOW,
            owner_role=roles[owner],
            owner_id=owner,
            estimate_hours=Decimal(0),
            logged_hours=(),
            status_history=status_path(calendar, created, created_week + 1, close),
            created_at=created,
            start_week=created_week + 1,
            baseline_end_week=close,
            actual_end_week=close,
            acceptance_criteria=(f"{title} no longer happens",),
            requirement_links=("REQ-FIN-061",),
            on_critical_path=False,
            calendar=calendar,
            description=description,
        )
        work_item_id = book.add(draft)
        used.add(work_item_id)
        weekly = REAL_HOURS if is_real else COSMETIC_HOURS
        moved = sum(
            (
                book.move(owner, week, weekly, work_item_id, keep=used)
                for week in range(created_week + 1, close + 1)
            ),
            Decimal(0),
        )
        estimate = estimate_from(moved, f"{STORYLINE_ID} bug {title!r}")
        book.put(replace(book[work_item_id], estimate_hours=estimate))
        (real if is_real else cosmetic).append(work_item_id)
    return FinanceBugs(start, tuple(cosmetic), tuple(real))


def retype_background_bugs(book: PlanBook, plan: FinanceBugs, used: set[str]) -> None:
    """Make background Finance Bugs open in weeks start..last a Task, with a unique title."""
    planted = {*plan.cosmetic_ids, *plan.real_ids}
    for item in list(book):
        if (
            item.workstream_id != WORKSTREAM_ID
            or not is_bug(item)
            or item.work_item_id in planted
            or not any(_open(item, week) for week in range(plan.start_week, plan.last_week + 1))
        ):
            continue
        subject = item.title.removeprefix(f"{VERBS[WorkItemType.BUG][0]} ")
        title = book.unique_title(WORKSTREAM_ID, f"{VERBS[WorkItemType.TASK][0]} {subject}")
        book.put(replace(item, type=WorkItemType.TASK, severity=None, title=title))
        used.add(item.work_item_id)


def _open(plan: WorkItemPlan, week: int) -> bool:
    """Say whether the Work Item exists and is not Done at the end of ``week``."""
    if not is_known(plan, week):
        return False
    week_end = plan.calendar.week_end(week)
    latest = [c for c in plan.status_history if c.changed_at < week_end][-1]
    return latest.status is not WorkItemStatus.DONE
