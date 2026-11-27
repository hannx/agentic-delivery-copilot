"""PlanBook: moving hours within a person's week, adding Work Items and renumbering."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest

from delivery_contracts.work_items import StatusChange, WeeklyHours, WorkItemStatus, WorkItemType
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.storylines.editing import (
    PlanBook,
    StorylinePlantingError,
    choose,
    estimate_from,
    normalised_title,
    tenths,
)
from mcp_delivery_data.work_items import WorkItemPlan

CALENDAR = ProgramCalendar(date(2026, 3, 2))


def _plan(
    work_item_id: str, hours: tuple[tuple[int, str], ...], created_day: int = 0
) -> WorkItemPlan:
    created = CALENDAR.at(1, 0, 8) + timedelta(days=created_day)
    return WorkItemPlan(
        work_item_id=work_item_id,
        workstream_id="WS-SCM",
        title=f"Item {work_item_id}",
        type=WorkItemType.TASK,
        severity=None,
        owner_role="Data Analyst",
        owner_id="P-010",
        estimate_hours=Decimal(20),
        logged_hours=tuple(
            WeeklyHours(week=week, person_id="P-010", hours=Decimal(h)) for week, h in hours
        ),
        status_history=(StatusChange(status=WorkItemStatus.TO_DO, changed_at=created),),
        created_at=created,
        start_week=1,
        baseline_end_week=2,
        actual_end_week=2,
        acceptance_criteria=("Works",),
        requirement_links=("REQ-SCM-001",),
        on_critical_path=False,
        calendar=CALENDAR,
    )


def _book() -> PlanBook:
    return PlanBook((_plan("SCM-500", ((1, "16"), (2, "12"))), _plan("SCM-501", ((1, "8"),))))


def test_move_takes_from_the_largest_entry_and_keeps_the_week_total() -> None:
    book = _book()
    new_id = book.add(replace(_plan("X", ()), title="Planted"))
    moved = book.move("P-010", 1, Decimal("10.05"), new_id)
    assert moved == Decimal("10.0")
    assert [e.hours for e in book["SCM-500"].logged_hours] == [Decimal(6), Decimal(12)]
    assert [e.hours for e in book["SCM-501"].logged_hours] == [Decimal(8)]
    assert book.hours_of("P-010", 1) == Decimal(24)
    assert book.touched_ids == {"SCM-500"}


def test_take_removes_emptied_entries_and_respects_keep() -> None:
    book = _book()
    assert book.take("P-010", 1, Decimal(30), keep=("SCM-501",)) == Decimal(16)
    assert [e.week for e in book["SCM-500"].logged_hours] == [2]
    assert book["SCM-501"].logged_hours[0].hours == Decimal(8)


def test_give_merges_into_the_persons_entry_of_the_week() -> None:
    book = _book()
    book.give("SCM-501", "P-010", 1, Decimal(4))
    book.give("SCM-501", "P-011", 1, Decimal(3))
    book.give("SCM-501", "P-011", 2, Decimal(0))
    entries = [(e.week, e.person_id, e.hours) for e in book["SCM-501"].logged_hours]
    assert entries == [(1, "P-010", Decimal(12)), (1, "P-011", Decimal(3))]


def test_unique_title_adds_a_part_number_against_normalised_titles() -> None:
    book = _book()
    assert book.unique_title("WS-SCM", "ITEM  scm-500") == "ITEM  scm-500 (part 2)"
    assert book.unique_title("WS-SCM", "Fresh title") == "Fresh title"
    assert normalised_title("  Item\tSCM-500 ") == "item scm-500"


def test_finish_renumbers_in_creation_order_from_the_lowest_number() -> None:
    book = _book()
    early = book.add(replace(_plan("X", ()), created_at=CALENDAR.at(1, 0, 7)))
    tie = book.add(_plan("Y", ()))
    plans, id_map = book.finish()
    assert id_map == {early: "SCM-500", "SCM-500": "SCM-501", "SCM-501": "SCM-502", tie: "SCM-503"}
    assert [p.work_item_id for p in plans] == ["SCM-500", "SCM-501", "SCM-502", "SCM-503"]


def test_finish_moves_the_offset_down_to_stay_three_digits() -> None:
    book = PlanBook((_plan("SCM-998", ()), _plan("SCM-999", (), created_day=1)))
    book.add(_plan("X", (), created_day=2))
    plans, _ = book.finish()
    assert [p.work_item_id for p in plans] == ["SCM-997", "SCM-998", "SCM-999"]


def test_remove_and_unknown_put() -> None:
    book = _book()
    book.remove("SCM-501")
    assert [p.work_item_id for p in book] == ["SCM-500"]
    assert "SCM-501" in book.touched_ids
    with pytest.raises(KeyError, match="SCM-777"):
        book.put(_plan("SCM-777", ()))


def test_tenths_round_down() -> None:
    assert tenths(Decimal("3.99")) == Decimal("3.9")


def test_movable_counts_the_persons_week_outside_keep() -> None:
    book = _book()
    assert book.movable("P-010", 1) == Decimal(24)
    assert book.movable("P-010", 1, keep=("SCM-500",)) == Decimal(8)
    assert book.movable("P-010", 3) == 0


def test_choose_and_estimate_name_what_cannot_be_planted() -> None:
    rng = random.Random(1)  # noqa: S311 - seeded test data, not cryptography
    assert choose(rng, ["only"], "a thing") == "only"
    with pytest.raises(StorylinePlantingError, match="SL-9 lead"):
        choose(rng, [], "SL-9 lead")
    assert estimate_from(Decimal("3.2"), "a bug") == Decimal(4)
    with pytest.raises(StorylinePlantingError, match="a bug"):
        estimate_from(Decimal(0), "a bug")


def test_finish_refuses_a_workstream_with_only_planted_items() -> None:
    book = PlanBook(())
    book.add(_plan("X", ()))
    with pytest.raises(StorylinePlantingError, match="WS-SCM"):
        book.finish()
