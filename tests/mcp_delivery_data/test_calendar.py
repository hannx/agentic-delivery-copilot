"""Program calendar: week boundaries and moments inside a week, all UTC."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta, timezone

import pytest

from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.clock import FixedClock

MONDAY = date(2026, 3, 2)


def test_program_starts_on_the_clock_date_when_it_is_a_monday() -> None:
    clock = FixedClock(datetime(2026, 3, 2, 15, 0, tzinfo=UTC))
    assert ProgramCalendar.from_clock(clock).start == MONDAY


def test_program_starts_on_the_next_monday_after_a_wednesday() -> None:
    clock = FixedClock(datetime(2026, 3, 4, 8, 0, tzinfo=UTC))
    assert ProgramCalendar.from_clock(clock).start == date(2026, 3, 9)


def test_clock_date_is_read_in_utc() -> None:
    # Monday 01:00 at UTC+3 is still Sunday in UTC, so the Program starts that Monday.
    clock = FixedClock(datetime(2026, 3, 2, 1, 0, tzinfo=timezone(timedelta(hours=3))))
    assert ProgramCalendar.from_clock(clock).start == MONDAY


def test_calendar_refuses_a_start_that_is_not_a_monday() -> None:
    with pytest.raises(ValueError, match="Monday"):
        ProgramCalendar(date(2026, 3, 3))


def test_week_start_end_and_friday() -> None:
    calendar = ProgramCalendar(MONDAY)
    assert calendar.week_start(1) == MONDAY
    assert calendar.week_start(3) == date(2026, 3, 16)
    assert calendar.week_end(1) == datetime(2026, 3, 9, 0, 0, tzinfo=UTC)
    assert calendar.friday(1) == date(2026, 3, 6)
    assert calendar.friday(10) == date(2026, 5, 8)


def test_at_gives_a_utc_moment_inside_the_week() -> None:
    calendar = ProgramCalendar(MONDAY)
    assert calendar.at(2, 3, 10) == datetime(2026, 3, 12, 10, 0, tzinfo=UTC)


@pytest.mark.parametrize(
    ("week", "weekday", "hour"), [(0, 0, 9), (1, 7, 9), (1, 0, 24), (1, -1, 9)]
)
def test_at_refuses_values_outside_a_week(week: int, weekday: int, hour: int) -> None:
    with pytest.raises(ValueError, match="must be"):
        ProgramCalendar(MONDAY).at(week, weekday, hour)


def test_week_numbers_start_at_one() -> None:
    with pytest.raises(ValueError, match="week"):
        ProgramCalendar(MONDAY).week_start(0)
