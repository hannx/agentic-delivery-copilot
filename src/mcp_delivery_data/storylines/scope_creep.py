"""SL-3 Scope Creep: the financial reporting pack is reopened for three new reports.

A Finance Work Item Done the week before the start week becomes the reporting pack, with
acceptance criteria that cover the agreed reports only. In the start week the client's
finance team reopens it (Monday 10:00) asking for three more reports, with no Change Request;
the team works on it again and closes it on Friday of start+1. Its hours come from the
owner's other Work Items in those weeks, so only Work Items whose owner has hours to move in
both weeks are candidates.
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass, replace
from decimal import Decimal

from delivery_contracts.work_items import StatusChange, WorkItemStatus
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.storylines.editing import (
    PlanBook,
    StorylinePlantingError,
    choose,
    is_bug,
)
from mcp_delivery_data.work_items import (
    DONE_HOUR,
    DONE_WEEKDAY,
    REVIEW_HOUR,
    REVIEW_WEEKDAY,
)

STORYLINE_ID = "SL-3"
NAME = "Scope Creep: three new reports and a reopened Work Item"
WORKSTREAM_ID = "WS-FIN"
START_WEEKS = (4, 6)
OWNER_ROLES = ("Functional Consultant", "Business Analyst", "ERP Developer")
TITLE = "Deliver the financial reporting pack"
ACCEPTANCE_CRITERIA = (
    "The reporting pack holds the agreed reports: profit and loss, balance sheet and cost "
    "centre report",
    "The agreed reports reconcile with the general ledger",
)
DESCRIPTION = (
    "Reopened by the client's finance team. They now also want three more reports in the "
    "pack: a cash forecast, intercompany balances and margin by product."
)
REOPEN_HOUR = 10
RESUME_HOUR = 11
SHARE_OF_WEEK = Decimal("0.4")
"""Share of the owner's week spent on the reopened Work Item in the start week and the next."""


@dataclass(frozen=True)
class ScopeCreep:
    """Where SL-3 is planted: its start week and the reopened Work Item."""

    start_week: int
    work_item_id: str

    def remap(self, id_map: Mapping[str, str]) -> ScopeCreep:
        """Return the same storyline with the renumbered Work Item ID."""
        return replace(self, work_item_id=id_map[self.work_item_id])


def plant_scope_creep(
    book: PlanBook, calendar: ProgramCalendar, rng: random.Random, used: set[str]
) -> ScopeCreep:
    """Draw the start week, then reopen a Finance Work Item Done the week before."""
    start = rng.randint(*START_WEEKS)
    candidates = sorted(
        (
            p
            for p in book
            if p.workstream_id == WORKSTREAM_ID
            and p.actual_end_week == start - 1
            and p.owner_role in OWNER_ROLES
            and not p.on_critical_path
            and not is_bug(p)
            and p.work_item_id not in used
            and all(
                book.movable(p.owner_id, week, keep=(*used, p.work_item_id))
                for week in (start, start + 1)
            )
        ),
        key=lambda p: p.work_item_id,
    )
    plan = choose(rng, candidates, f"{STORYLINE_ID} Work Item Done in week {start - 1}")
    used.add(plan.work_item_id)
    reopened = (
        StatusChange(status=WorkItemStatus.REOPENED, changed_at=calendar.at(start, 0, REOPEN_HOUR)),
        StatusChange(
            status=WorkItemStatus.IN_PROGRESS, changed_at=calendar.at(start, 0, RESUME_HOUR)
        ),
        StatusChange(
            status=WorkItemStatus.IN_REVIEW,
            changed_at=calendar.at(start + 1, REVIEW_WEEKDAY, REVIEW_HOUR),
        ),
        StatusChange(
            status=WorkItemStatus.DONE, changed_at=calendar.at(start + 1, DONE_WEEKDAY, DONE_HOUR)
        ),
    )
    book.put(
        replace(
            plan,
            title=book.unique_title(WORKSTREAM_ID, TITLE),
            acceptance_criteria=ACCEPTANCE_CRITERIA,
            status_history=(*plan.status_history, *reopened),
            description=DESCRIPTION,
            description_week=start,
        )
    )
    for week in (start, start + 1):
        share = book.hours_of(plan.owner_id, week) * SHARE_OF_WEEK
        if book.move(plan.owner_id, week, share, plan.work_item_id, keep=used) <= 0:
            msg = f"cannot plant {STORYLINE_ID}: no hours could be moved onto it in week {week}"
            raise StorylinePlantingError(msg)
    return ScopeCreep(start, plan.work_item_id)
