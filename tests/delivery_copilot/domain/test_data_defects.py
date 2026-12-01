"""Data defects and reopened Work Items, found by pure rules (FR-2, FR-11, FR-16 input).

Expected values are worked out by hand from the Program start date 2026-03-02 (a Monday):
week 1 is 2026-03-02 to 03-08, week 5 is 03-30 to 04-05, week 6 is 04-06 to 04-12.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from delivery_contracts.answer_key import DataDefectType
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.data_defects import (
    DataDefect,
    ReopenedWorkItem,
    find_data_defects,
    program_week,
    reopened_work_items,
)
from delivery_copilot.domain.untrusted_text import mark_untrusted

START = date(2026, 3, 2)
WorkItemFactory = Callable[..., WorkItem]
"""The ``work_item`` fixture: builds a valid Work Item; keywords replace raw fields."""


def _at(day: date) -> str:
    return datetime(day.year, day.month, day.day, 10, tzinfo=UTC).isoformat()


def _history(*steps: tuple[str, date]) -> list[dict[str, str]]:
    return [{"status": status, "changed_at": _at(day)} for status, day in steps]


def _hours(*entries: tuple[int, str]) -> list[dict[str, Any]]:
    return [{"week": week, "person_id": "P-001", "hours": hours} for week, hours in entries]


# --- program_week ---


def test_program_week_counts_from_the_start_date() -> None:
    assert program_week(START, datetime(2026, 3, 2, 0, 0, tzinfo=UTC)) == 1
    assert program_week(START, datetime(2026, 3, 8, 23, 0, tzinfo=UTC)) == 1
    assert program_week(START, datetime(2026, 3, 9, 0, 0, tzinfo=UTC)) == 2
    assert program_week(START, datetime(2026, 4, 3, 9, 0, tzinfo=UTC)) == 5


# --- clean data ---


def test_clean_work_items_have_no_defect(work_item: WorkItemFactory) -> None:
    assert find_data_defects((work_item("A-1"), work_item("A-2")), START) == ()


# --- Duplicate ---


def test_same_title_and_criteria_in_one_workstream_is_one_duplicate(
    work_item: WorkItemFactory,
) -> None:
    first = work_item("A-2", title="Load vendors", acceptance_criteria=["Vendors load"])
    second = work_item("A-1", title="  LOAD   vendors ", acceptance_criteria=["vendors  LOAD"])
    assert find_data_defects((first, second), START) == (
        DataDefect(DataDefectType.DUPLICATE, ("A-1", "A-2")),
    )


def test_marked_titles_and_criteria_differing_by_edge_whitespace_are_one_duplicate(
    work_item: WorkItemFactory,
) -> None:
    first = work_item(
        "A-2",
        title=mark_untrusted("Load vendors"),
        acceptance_criteria=[mark_untrusted("Vendors load")],
    )
    second = work_item(
        "A-1",
        title=mark_untrusted("  LOAD   vendors "),
        acceptance_criteria=[mark_untrusted(" vendors  LOAD ")],
    )
    assert find_data_defects((first, second), START) == (
        DataDefect(DataDefectType.DUPLICATE, ("A-1", "A-2")),
    )


def test_three_way_duplicate_is_one_defect_with_three_ids(work_item: WorkItemFactory) -> None:
    items = tuple(
        work_item(work_item_id, title="Load vendors", acceptance_criteria=["Vendors load"])
        for work_item_id in ("A-3", "A-1", "A-2")
    )
    assert find_data_defects(items, START) == (
        DataDefect(DataDefectType.DUPLICATE, ("A-1", "A-2", "A-3")),
    )


def test_same_title_in_two_workstreams_is_not_a_duplicate(work_item: WorkItemFactory) -> None:
    first = work_item("A-1", title="Load vendors", acceptance_criteria=["Vendors load"])
    second = work_item(
        "B-1", workstream_id="WS-B", title="Load vendors", acceptance_criteria=["Vendors load"]
    )
    assert find_data_defects((first, second), START) == ()


def test_same_title_with_other_criteria_is_not_a_duplicate(work_item: WorkItemFactory) -> None:
    first = work_item("A-1", title="Load vendors", acceptance_criteria=["Vendors load"])
    second = work_item("A-2", title="Load vendors", acceptance_criteria=["Vendors reconcile"])
    assert find_data_defects((first, second), START) == ()


# --- Missing Estimate ---


def test_a_work_item_without_estimate_is_flagged(work_item: WorkItemFactory) -> None:
    items = (work_item("A-1", estimate_hours=None), work_item("A-2", estimate_hours="0"))
    assert find_data_defects(items, START) == (
        DataDefect(DataDefectType.MISSING_ESTIMATE, ("A-1",)),
    )


# --- Due date past at creation ---


def test_due_date_before_creation_is_flagged_and_on_the_day_is_not(
    work_item: WorkItemFactory,
) -> None:
    created = _at(date(2026, 3, 10))
    late = work_item("A-1", created_at=created, current_due="2026-03-09")
    same_day = work_item("A-2", created_at=created, current_due="2026-03-10")
    assert find_data_defects((late, same_day), START) == (
        DataDefect(DataDefectType.DUE_DATE_PAST_AT_CREATION, ("A-1",)),
    )


# --- Hours after close ---


def test_hours_in_a_week_after_the_done_week_are_flagged(work_item: WorkItemFactory) -> None:
    history = _history(("To Do", date(2026, 3, 2)), ("Done", date(2026, 4, 3)))  # Done week 5
    after = work_item("A-1", status_history=history, logged_hours=_hours((5, "4"), (6, "1")))
    in_week = work_item("A-2", status_history=history, logged_hours=_hours((4, "4"), (5, "1")))
    assert find_data_defects((after, in_week), START) == (
        DataDefect(DataDefectType.HOURS_AFTER_CLOSE, ("A-1",)),
    )


def test_hours_after_a_reopen_not_closed_again_are_not_hours_after_close(
    work_item: WorkItemFactory,
) -> None:
    history = _history(
        ("Done", date(2026, 4, 3)),
        ("Reopened", date(2026, 4, 6)),
        ("In Progress", date(2026, 4, 6)),
    )
    item = work_item("A-1", status_history=history, logged_hours=_hours((6, "8")))
    assert find_data_defects((item,), START) == ()


def test_defects_come_in_type_order_then_by_id(work_item: WorkItemFactory) -> None:
    items = (
        work_item("A-9", estimate_hours=None),
        work_item("A-3", estimate_hours=None, title="Same", acceptance_criteria=["Same"]),
        work_item("A-4", title="Same", acceptance_criteria=["Same"]),
    )
    assert find_data_defects(items, START) == (
        DataDefect(DataDefectType.DUPLICATE, ("A-3", "A-4")),
        DataDefect(DataDefectType.MISSING_ESTIMATE, ("A-3",)),
        DataDefect(DataDefectType.MISSING_ESTIMATE, ("A-9",)),
    )


# --- Reopened Work Items ---


def test_a_delivered_work_item_that_was_reopened_is_listed(work_item: WorkItemFactory) -> None:
    history = _history(
        ("To Do", date(2026, 3, 16)),
        ("Done", date(2026, 4, 3)),  # week 5
        ("Reopened", date(2026, 4, 6)),  # week 6
        ("In Progress", date(2026, 4, 6)),
    )
    item = work_item(
        "FIN-1",
        workstream_id="WS-FIN",
        title="Reporting pack",
        status_history=history,
        logged_hours=_hours((4, "16"), (6, "16"), (7, "3.2")),
        acceptance_criteria=["Agreed reports", "Reconciled"],
        description="Reopened: three more reports wanted",
    )
    assert reopened_work_items((item, work_item("FIN-2")), START) == (
        ReopenedWorkItem(
            work_item_id="FIN-1",
            workstream_id="WS-FIN",
            title="Reporting pack",
            delivered_week=5,
            reopen_weeks=(6,),
            current_status=WorkItemStatus.IN_PROGRESS,
            hours_since_reopen=Decimal("19.2"),
            acceptance_criteria=("Agreed reports", "Reconciled"),
            description="Reopened: three more reports wanted",
        ),
    )


def test_every_reopen_after_a_done_is_a_reopen_week(work_item: WorkItemFactory) -> None:
    history = _history(
        ("Done", date(2026, 3, 13)),  # week 2
        ("Reopened", date(2026, 3, 16)),  # week 3
        ("Done", date(2026, 3, 27)),  # week 4
        ("Reopened", date(2026, 4, 6)),  # week 6
    )
    [listed] = reopened_work_items((work_item("A-1", status_history=history),), START)
    assert (listed.delivered_week, listed.reopen_weeks) == (2, (3, 6))
    assert listed.current_status is WorkItemStatus.REOPENED
    assert listed.hours_since_reopen == Decimal(0)
    assert listed.description is None


def test_reopened_without_a_prior_done_is_not_listed(work_item: WorkItemFactory) -> None:
    history = _history(("To Do", date(2026, 3, 2)), ("Reopened", date(2026, 3, 9)))
    assert reopened_work_items((work_item("A-1", status_history=history),), START) == ()


def test_reopened_work_items_come_by_id(work_item: WorkItemFactory) -> None:
    history = _history(("Done", date(2026, 3, 13)), ("Reopened", date(2026, 3, 16)))
    items = (work_item("B-1", status_history=history), work_item("A-1", status_history=history))
    assert [item.work_item_id for item in reopened_work_items(items, START)] == ["A-1", "B-1"]


def test_same_criteria_in_another_order_is_one_duplicate(work_item: WorkItemFactory) -> None:
    first = work_item("A-1", title="Load vendors", acceptance_criteria=["Load", "Reconcile"])
    second = work_item("A-2", title="Load vendors", acceptance_criteria=["reconcile", "Load"])
    assert find_data_defects((first, second), START) == (
        DataDefect(DataDefectType.DUPLICATE, ("A-1", "A-2")),
    )


def test_a_reopen_counts_once_per_done(work_item: WorkItemFactory) -> None:
    history = _history(
        ("Done", date(2026, 3, 13)),  # week 2
        ("Reopened", date(2026, 3, 16)),  # week 3
        ("Reopened", date(2026, 4, 6)),  # week 6, not delivered again in between
    )
    [listed] = reopened_work_items((work_item("A-1", status_history=history),), START)
    assert (listed.delivered_week, listed.reopen_weeks) == (2, (3,))
