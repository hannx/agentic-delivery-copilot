"""Rule-detectable data defects and reopened Work Items (FR-2, FR-11, FR-16 input; G-8).

Pure rules over one week's Work Items. Four defect types are found:

- **Duplicate:** two or more Work Items in one Workstream with the same normalised title
  and the same normalised acceptance criteria (casefold, whitespace collapsed; the
  criteria compared as a set, in any order).
- **Missing Estimate:** a Work Item with no Estimate. An Estimate of 0 counts as present:
  only a missing Estimate is a defect.
- **Due date past at creation:** the current due date lies before the creation date.
- **Hours after close:** the latest status is Done and hours were logged in a Program week
  after the week of that Done change. A Work Item reopened and not closed again is open, so
  its new hours do not count.

A **reopened Work Item** is one with a ``Reopened`` status change that follows a ``Done``
change: delivered work that was opened again, the input to later Scope Creep analysis.
Each Done counts for one reopen: a second Reopened with no new Done in between is not a
new reopen.
Source data is never corrected here; defects are only reported.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Final

from delivery_contracts.answer_key import DataDefectType
from delivery_contracts.work_items import StatusChange, WorkItem, WorkItemStatus
from delivery_copilot.domain.untrusted_text import unmark

DAYS_PER_WEEK: Final = 7
FIRST_WEEK: Final = 1
MIN_DUPLICATES: Final = 2
"""A Duplicate needs at least this many Work Items."""

DEFECT_TYPE_ORDER: Final = (
    DataDefectType.DUPLICATE,
    DataDefectType.MISSING_ESTIMATE,
    DataDefectType.DUE_DATE_PAST_AT_CREATION,
    DataDefectType.HOURS_AFTER_CLOSE,
)
"""The defect types these rules find, in the order they are reported."""


@dataclass(frozen=True)
class DataDefect:
    """One data defect: its type and the Work Items it is about (sorted IDs)."""

    defect_type: DataDefectType
    work_item_ids: tuple[str, ...]


@dataclass(frozen=True)
class ReopenedWorkItem:
    """A delivered Work Item that was reopened, as input for Scope Creep analysis.

    ``title``, ``acceptance_criteria`` and ``description`` are untrusted source text,
    copied verbatim: they must be delimited and marked as data before they reach a prompt
    (FR-46), and shown escaped.

    Attributes:
        work_item_id: The Work Item.
        workstream_id: Its Workstream.
        title: Its title (source text).
        delivered_week: Program week of the Done change the first reopen follows.
        reopen_weeks: Program week of each ``Reopened`` change that follows a new Done change.
        current_status: Its latest status.
        hours_since_reopen: Hours logged from the first reopen week on, unrounded.
        acceptance_criteria: Its acceptance criteria (source text).
        description: Its description, which says what changed (source text), if any.
    """

    work_item_id: str
    workstream_id: str
    title: str
    delivered_week: int
    reopen_weeks: tuple[int, ...]
    current_status: WorkItemStatus
    hours_since_reopen: Decimal
    acceptance_criteria: tuple[str, ...]
    description: str | None


def program_week(start_date: date, moment: datetime) -> int:
    """Return the Program week ``moment`` falls in; week 1 starts on ``start_date``."""
    return (moment.date() - start_date).days // DAYS_PER_WEEK + FIRST_WEEK


def _normalised(text: str) -> str:
    """Casefold and collapse whitespace of the unmarked text, so markers never join a word."""
    return " ".join(unmark(text).casefold().split())


def _duplicates(work_items: Iterable[WorkItem]) -> list[DataDefect]:
    groups: dict[tuple[str, str, tuple[str, ...]], list[str]] = defaultdict(list)
    for item in work_items:
        criteria = tuple(sorted(_normalised(c) for c in item.acceptance_criteria))
        groups[(item.workstream_id, _normalised(item.title), criteria)].append(item.work_item_id)
    return [
        DataDefect(DataDefectType.DUPLICATE, tuple(sorted(ids)))
        for ids in groups.values()
        if len(ids) >= MIN_DUPLICATES
    ]


def _has_hours_after_close(item: WorkItem, start_date: date) -> bool:
    latest = item.status_history[-1]
    if latest.status is not WorkItemStatus.DONE:
        return False
    closed_week = program_week(start_date, latest.changed_at)
    return any(entry.week > closed_week for entry in item.logged_hours)


def _single(work_items: Iterable[WorkItem], start_date: date) -> list[DataDefect]:
    found: list[DataDefect] = []
    for item in work_items:
        ids = (item.work_item_id,)
        if item.estimate_hours is None:
            found.append(DataDefect(DataDefectType.MISSING_ESTIMATE, ids))
        if item.current_due < item.created_at.date():
            found.append(DataDefect(DataDefectType.DUE_DATE_PAST_AT_CREATION, ids))
        if _has_hours_after_close(item, start_date):
            found.append(DataDefect(DataDefectType.HOURS_AFTER_CLOSE, ids))
    return found


def find_data_defects(work_items: Iterable[WorkItem], start_date: date) -> tuple[DataDefect, ...]:
    """Return the week's Duplicate, Missing Estimate, due-date and hours-after-close defects.

    Args:
        work_items: The week's valid Work Items.
        start_date: The Program start date, the first day of week 1.

    Returns:
        Each defect once, by type (in ``DEFECT_TYPE_ORDER``) and then by Work Item IDs.
    """
    items = tuple(work_items)
    found = _duplicates(items) + _single(items, start_date)
    return tuple(
        sorted(
            found,
            key=lambda defect: (DEFECT_TYPE_ORDER.index(defect.defect_type), defect.work_item_ids),
        )
    )


def _reopens(history: Iterable[StatusChange]) -> list[tuple[StatusChange, StatusChange]]:
    """Return each Reopened change that follows a Done change, with the latest Done before it."""
    pairs: list[tuple[StatusChange, StatusChange]] = []
    last_done: StatusChange | None = None
    for change in history:
        if change.status is WorkItemStatus.DONE:
            last_done = change
        elif change.status is WorkItemStatus.REOPENED and last_done is not None:
            pairs.append((last_done, change))
            last_done = None  # one reopen per delivery
    return pairs


def _reopened(item: WorkItem, start_date: date) -> ReopenedWorkItem | None:
    pairs = _reopens(item.status_history)
    if not pairs:
        return None
    delivered, first_reopen = pairs[0]
    reopen_weeks = tuple(program_week(start_date, reopen.changed_at) for _, reopen in pairs)
    first_week = program_week(start_date, first_reopen.changed_at)
    hours = sum(
        (entry.hours for entry in item.logged_hours if entry.week >= first_week), Decimal(0)
    )
    return ReopenedWorkItem(
        work_item_id=item.work_item_id,
        workstream_id=item.workstream_id,
        title=item.title,
        delivered_week=program_week(start_date, delivered.changed_at),
        reopen_weeks=reopen_weeks,
        current_status=item.status_history[-1].status,
        hours_since_reopen=hours,
        acceptance_criteria=item.acceptance_criteria,
        description=item.description,
    )


def reopened_work_items(
    work_items: Iterable[WorkItem], start_date: date
) -> tuple[ReopenedWorkItem, ...]:
    """Return the week's delivered Work Items that were reopened, by Work Item ID.

    A ``Reopened`` change counts only when a ``Done`` change comes before it.

    Args:
        work_items: The week's valid Work Items.
        start_date: The Program start date, the first day of week 1.
    """
    found = (_reopened(item, start_date) for item in work_items)
    return tuple(
        sorted((item for item in found if item is not None), key=lambda item: item.work_item_id)
    )
