"""SL-6 Tax API misattribution trap: the tax engine connector is blocked by the client.

An Integrations Work Item in progress in the start week, ending at start+2 or later, becomes
the tax engine connector. It is Blocked from Tuesday of the start week to Monday of start+1;
from the start week its description says it waits for the client to renew its expired
e-signature certificate, with the expiry date. Story 1.7 adds the status meeting where the
Integration Architect is quoted (and the Process Owner speaks just before, about tax).

When no Work Item runs that long, one in progress in the start week is merged with the same
owner's next Work Item, so the connector spans both (Estimates and hours added up).
"""

from __future__ import annotations

import random
from collections.abc import Mapping
from dataclasses import dataclass, replace
from datetime import timedelta

from delivery_contracts.work_items import StatusChange, WorkItemStatus
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.storylines.editing import PlanBook, choose
from mcp_delivery_data.work_items import WorkItemPlan, status_path

STORYLINE_ID = "SL-6"
NAME = "Tax API misattribution trap"
WORKSTREAM_ID = "WS-INT"
START_WEEKS = (4, 7)
MIN_WEEKS_AFTER_START = 2
"""The connector ends at start+2 or later."""
TITLE = "Build the tax engine connector for e-invoice signing"
BLOCK_WEEKDAY, BLOCK_HOUR = 1, 10
UNBLOCK_WEEKDAY, UNBLOCK_HOUR = 0, 10
SPEAKER_ROLE = "Integration Architect"
DECOY_ROLE = "Process Owner"
"""Who is quoted in Story 1.7's meeting, and who speaks just before in similar words."""


@dataclass(frozen=True)
class TaxApi:
    """Where SL-6 is planted: its start week, the blocked connector and the meeting roles."""

    start_week: int
    work_item_id: str
    certificate_expiry: str
    speaker_role: str = SPEAKER_ROLE
    decoy_role: str = DECOY_ROLE

    def remap(self, id_map: Mapping[str, str]) -> TaxApi:
        """Return the same storyline with the renumbered Work Item ID."""
        return replace(self, work_item_id=id_map[self.work_item_id])


def _eligible(plan: WorkItemPlan, start: int, used: set[str]) -> bool:
    return (
        plan.workstream_id == WORKSTREAM_ID
        and not plan.on_critical_path
        and plan.start_week <= start <= plan.actual_end_week
        and plan.work_item_id not in used
    )


def _merge(book: PlanBook, first: WorkItemPlan, second: WorkItemPlan) -> WorkItemPlan:
    """Join a Work Item with the same owner's next one into one longer Work Item."""
    estimate = None
    if first.estimate_hours is not None and second.estimate_hours is not None:
        estimate = first.estimate_hours + second.estimate_hours
    merged = replace(
        first,
        estimate_hours=estimate,
        logged_hours=tuple(
            sorted((*first.logged_hours, *second.logged_hours), key=lambda e: (e.week, e.person_id))
        ),
        baseline_end_week=second.baseline_end_week,
        actual_end_week=second.actual_end_week,
        status_history=status_path(
            first.calendar, first.created_at, first.start_week, second.actual_end_week
        ),
    )
    book.remove(second.work_item_id)
    return merged


def _connector(book: PlanBook, start: int, rng: random.Random, used: set[str]) -> WorkItemPlan:
    """Pick a Work Item running to start+2 or later, or merge one with its successor."""
    last = start + MIN_WEEKS_AFTER_START
    eligible = sorted((p for p in book if _eligible(p, start, used)), key=lambda p: p.work_item_id)
    if long_enough := [p for p in eligible if p.actual_end_week >= last]:
        return choose(rng, long_enough, f"{STORYLINE_ID} tax engine connector")
    pairs = [
        (first, second)
        for first in eligible
        for second in sorted(book, key=lambda p: p.work_item_id)
        if second.owner_id == first.owner_id
        and second.start_week == first.actual_end_week + 1
        and second.actual_end_week >= last
        and not second.on_critical_path
        and second.work_item_id not in used
    ]
    first, second = choose(rng, pairs, f"{STORYLINE_ID} tax engine connector")
    return _merge(book, first, second)


def plant_tax_api(
    book: PlanBook, calendar: ProgramCalendar, rng: random.Random, used: set[str]
) -> TaxApi:
    """Draw the start week and block the tax engine connector for nearly a week."""
    start = rng.randint(*START_WEEKS)
    plan = _connector(book, start, rng, used)
    expiry = calendar.week_start(start) - timedelta(days=1)
    blocked = (
        StatusChange(
            status=WorkItemStatus.BLOCKED,
            changed_at=calendar.at(start, BLOCK_WEEKDAY, BLOCK_HOUR),
        ),
        StatusChange(
            status=WorkItemStatus.IN_PROGRESS,
            changed_at=calendar.at(start + 1, UNBLOCK_WEEKDAY, UNBLOCK_HOUR),
        ),
    )
    history = sorted((*plan.status_history, *blocked), key=lambda change: change.changed_at)
    description = (
        "Blocked: the tax engine rejects our signed test calls because the client's "
        f"e-signature certificate expired on {expiry.isoformat()}. Waiting for the client "
        "to renew it."
    )
    book.put(
        replace(
            plan,
            title=book.unique_title(WORKSTREAM_ID, TITLE),
            status_history=tuple(history),
            description=description,
            description_week=start,
        )
    )
    used.add(plan.work_item_id)
    return TaxApi(start, plan.work_item_id, expiry.isoformat())
