"""Program calendar: weeks counted from a start Monday, all times in UTC."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta

from mcp_delivery_data.clock import Clock

DAYS_PER_WEEK = 7
HOURS_PER_DAY = 24
FRIDAY = 4
"""Weekday number of Friday (Monday is 0)."""


@dataclass(frozen=True)
class ProgramCalendar:
    """Maps Program week numbers (from 1) to dates and UTC moments."""

    start: date

    def __post_init__(self) -> None:
        """Refuse a start date that is not a Monday."""
        if self.start.weekday() != 0:
            msg = f"Program start must be a Monday, got {self.start.isoformat()}"
            raise ValueError(msg)

    @classmethod
    def from_clock(cls, clock: Clock) -> ProgramCalendar:
        """Start the Program on the Monday on or after the clock's current UTC date."""
        today = clock.now().astimezone(UTC).date()
        return cls(today + timedelta(days=-today.weekday() % DAYS_PER_WEEK))

    def week_start(self, week: int) -> date:
        """Return the Monday of ``week``."""
        _check_week(week)
        return self.start + timedelta(weeks=week - 1)

    def week_end(self, week: int) -> datetime:
        """Return the exclusive end of ``week``: Monday 00:00 UTC after it."""
        return datetime.combine(self.week_start(week) + timedelta(weeks=1), time(0), UTC)

    def friday(self, week: int) -> date:
        """Return the Friday of ``week``."""
        return self.week_start(week) + timedelta(days=FRIDAY)

    def at(self, week: int, weekday: int, hour: int) -> datetime:
        """Return the UTC moment at ``hour``:00 on ``weekday`` (Monday is 0) of ``week``."""
        if not 0 <= weekday < DAYS_PER_WEEK:
            msg = f"weekday must be 0-6, got {weekday}"
            raise ValueError(msg)
        if not 0 <= hour < HOURS_PER_DAY:
            msg = f"hour must be 0-23, got {hour}"
            raise ValueError(msg)
        day = self.week_start(week) + timedelta(days=weekday)
        return datetime.combine(day, time(hour), UTC)


def _check_week(week: int) -> None:
    """Refuse a week number below 1."""
    if week < 1:
        msg = f"week must be 1 or later, got {week}"
        raise ValueError(msg)
