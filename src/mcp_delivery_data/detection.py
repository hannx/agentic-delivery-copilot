"""Detection rules: when the evidence in the rendered snapshots is first sufficient.

Every rule reads only what an agent can see (the weekly snapshots, or the finance figures
computed from them), never the planting parameters, so a detection week is computed, not
copied (Story 1.6). Snapshot sequences are in week order; each rule returns the first week
it fires, per record where it is about records.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from datetime import date, datetime
from decimal import Decimal

from delivery_contracts.answer_key import ExpectedFinanceFigures
from delivery_contracts.context import DependencyStatus, ReadinessStatus
from delivery_contracts.work_items import WorkItem, WorkItemStatus, WorkItemType
from mcp_delivery_data.master_data import READY_BY_WEEK
from mcp_delivery_data.snapshots import Snapshot

OVERSPEND_RATIO = Decimal("1.15")
"""A Workstream is overspent when Actual Cost / Planned Value to date is above this (FR-13)."""
LOCAL_BURN_RATIO = Decimal("1.5")
"""A Work Item burns locally when its logged hours reach this multiple of its Estimate."""
FULL = Decimal(100)
DAYS_PER_WEEK = 7
TREND_WEEKS = 2
"""Readiness is projected at its average progress over this many past weeks."""


def week_of(start: date, moment: datetime) -> int:
    """Return the Program week a moment falls in."""
    return (moment.date() - start).days // DAYS_PER_WEEK + 1


def _first(found: dict[str, int], key: str, week: int) -> None:
    found.setdefault(key, week)


def workstream_burn(figures: ExpectedFinanceFigures, workstream_id: str) -> Decimal | None:
    """Return Actual Cost / Planned Value to date of a Workstream; ``None`` without PV."""
    evm = next(e for e in figures.evm if e.scope_id == workstream_id)
    if not evm.planned_value:
        return None
    return evm.actual_cost / evm.planned_value


def overspend_weeks(
    finance: Sequence[ExpectedFinanceFigures], workstream_ids: Iterable[str]
) -> dict[str, int]:
    """First week each Workstream's burn is more than 15% over plan."""
    found: dict[str, int] = {}
    for figures in finance:
        for workstream_id in workstream_ids:
            burn = workstream_burn(figures, workstream_id)
            if burn is not None and burn > OVERSPEND_RATIO:
                _first(found, workstream_id, figures.week)
    return found


def first_overspend_week(
    finance: Sequence[ExpectedFinanceFigures], workstream_id: str, from_week: int
) -> int | None:
    """First week on or after ``from_week`` the Workstream's burn is more than 15% over plan."""
    for figures in finance:
        burn = workstream_burn(figures, workstream_id)
        if figures.week >= from_week and burn is not None and burn > OVERSPEND_RATIO:
            return figures.week
    return None


def _logged(item: WorkItem) -> Decimal:
    return sum((entry.hours for entry in item.logged_hours), Decimal(0))


def local_burn_work_item_ids(view: Snapshot, workstream_id: str) -> tuple[str, ...]:
    """The Workstream's Work Items at local burn in ``view``, sorted.

    Local burn here is the product's overspend anchor rule (storyline scripts "Local burn",
    PRD routing matrix row 2, at FR-29's 1.5 times; owner approval 2026-12-01): hours logged
    so far at least 1.5 times a positive Estimate. A missing or zero Estimate defines no
    ratio, so it never counts. Each ID is listed once.
    """
    return tuple(
        sorted(
            {
                item.work_item_id
                for item in view.work_items
                if item.workstream_id == workstream_id
                and item.estimate_hours is not None
                and item.estimate_hours > 0
                and _logged(item) >= LOCAL_BURN_RATIO * item.estimate_hours
            }
        )
    )


def local_burn_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week each Work Item's logged hours reach 1.5 times its Estimate."""
    found: dict[str, int] = {}
    for view in views:
        for item in view.work_items:
            estimate = item.estimate_hours
            if estimate is not None and _logged(item) >= LOCAL_BURN_RATIO * estimate:
                _first(found, item.work_item_id, view.week)
    return found


def late_milestone_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week each Milestone is forecast after its baseline date."""
    found: dict[str, int] = {}
    for view in views:
        for milestone in view.milestones:
            if milestone.forecast_date > milestone.baseline_date:
                _first(found, milestone.milestone_id, view.week)
    return found


def blocked_critical_dependency_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week each Dependency is Blocked while naming a critical-path Work Item (FR-12)."""
    found: dict[str, int] = {}
    for view in views:
        critical = {item.work_item_id for item in view.work_items if item.on_critical_path}
        for dependency in view.context.dependencies:
            if dependency.status is DependencyStatus.BLOCKED and critical & set(
                dependency.work_item_ids
            ):
                _first(found, dependency.dependency_id, view.week)
    return found


def readiness_at_risk_week(views: Sequence[Snapshot]) -> int | None:
    """First week a critical Master Data table can no longer be Ready by the end of week 6.

    A critical table that is not Ready and already had progress two weeks before is projected
    to week 6 at its average progress over the last two weeks; the rule fires when that
    projection is below 100.
    """
    by_week = {view.week: view for view in views}
    for view in views:
        earlier = by_week.get(view.week - TREND_WEEKS)
        if earlier is None:
            continue
        before = {t.table_id: t.readiness_pct for t in earlier.context.master_data_tables}
        for table in view.context.master_data_tables:
            past = before.get(table.table_id, Decimal(0))
            if not table.critical or table.readiness_status is ReadinessStatus.READY or not past:
                continue
            pace = (table.readiness_pct - past) / TREND_WEEKS
            if table.readiness_pct + pace * (READY_BY_WEEK - view.week) < FULL:
                return view.week
    return None


def first_status_weeks(views: Sequence[Snapshot], status: WorkItemStatus) -> dict[str, int]:
    """First week each Work Item's history shows ``status``."""
    found: dict[str, int] = {}
    for view in views:
        for item in view.work_items:
            if any(change.status is status for change in item.status_history):
                _first(found, item.work_item_id, view.week)
    return found


def _is_open(item: WorkItem) -> bool:
    return item.status_history[-1].status is not WorkItemStatus.DONE


def open_bug_count_week(views: Sequence[Snapshot], workstream_id: str, count: int) -> int | None:
    """First week a Workstream has at least ``count`` open Bugs at the same time."""
    for view in views:
        open_bugs = [
            item
            for item in view.work_items
            if item.workstream_id == workstream_id
            and item.type is WorkItemType.BUG
            and _is_open(item)
        ]
        if len(open_bugs) >= count:
            return view.week
    return None


def all_done_week(views: Sequence[Snapshot], work_item_ids: Iterable[str]) -> int | None:
    """First week every one of the Work Items is Done."""
    wanted = set(work_item_ids)
    for view in views:
        done = {i.work_item_id for i in view.work_items if not _is_open(i)}
        if wanted <= done:
            return view.week
    return None


def _normalised(title: str) -> str:
    return " ".join(title.casefold().split())


def duplicate_groups(views: Sequence[Snapshot]) -> list[tuple[tuple[str, ...], int]]:
    """Duplicate Work Items: same normalised title and acceptance criteria, one Workstream.

    Returns each group's IDs (sorted) with the first week the group has two members.
    """
    found: dict[tuple[str, ...], int] = {}
    for view in views:
        groups: dict[tuple[object, ...], list[str]] = defaultdict(list)
        for item in view.work_items:
            key = (item.workstream_id, _normalised(item.title), item.acceptance_criteria)
            groups[key].append(item.work_item_id)
        for ids in groups.values():
            if len(ids) > 1:
                found.setdefault(tuple(sorted(ids)), view.week)
    return sorted(found.items(), key=lambda pair: (pair[1], pair[0]))


def missing_estimate_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week each Work Item without an Estimate is in the data."""
    found: dict[str, int] = {}
    for view in views:
        for item in view.work_items:
            if item.estimate_hours is None:
                _first(found, item.work_item_id, view.week)
    return found


def due_past_at_creation_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """Work Items whose due date, when first seen, was already before their creation date."""
    seen: set[str] = set()
    found: dict[str, int] = {}
    for view in views:
        for item in view.work_items:
            if item.work_item_id in seen:
                continue
            seen.add(item.work_item_id)
            if item.current_due < item.created_at.date():
                found[item.work_item_id] = view.week
    return found


def hours_after_close_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week a Done Work Item shows hours logged in a week after the one it was closed in.

    A Work Item reopened since is not closed, so its new hours do not count.
    """
    found: dict[str, int] = {}
    for view in views:
        start = view.program.start_date
        for item in view.work_items:
            latest = item.status_history[-1]
            if latest.status is not WorkItemStatus.DONE:
                continue
            closed_week = week_of(start, latest.changed_at)
            if any(entry.week > closed_week for entry in item.logged_hours):
                _first(found, item.work_item_id, view.week)
    return found


def wrong_work_item_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week a Work Item has hours from a person staffed on another Workstream."""
    found: dict[str, int] = {}
    for view in views:
        home = {(r.week, r.person_id): r.workstream_id for r in view.staffing}
        for item in view.work_items:
            for entry in item.logged_hours:
                staffed = home.get((entry.week, entry.person_id))
                if staffed is not None and staffed != item.workstream_id:
                    _first(found, item.work_item_id, view.week)
    return found


def unlinked_drawdown_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week each contingency drawdown linked to nothing is in the data."""
    found: dict[str, int] = {}
    for view in views:
        for drawdown in view.finance.contingency_drawdowns:
            if (
                drawdown.work_item_id is None
                and drawdown.risk_id is None
                and (drawdown.dependency_id is None)
            ):
                _first(found, drawdown.drawdown_id, view.week)
    return found


def utterance_weeks(views: Sequence[Snapshot]) -> dict[str, int]:
    """First week each utterance is in the data: the first snapshot whose Transcripts hold it."""
    found: dict[str, int] = {}
    for view in views:
        for transcript in view.transcripts:
            for utterance in transcript.utterances:
                _first(found, utterance.utterance_id, view.week)
    return found
