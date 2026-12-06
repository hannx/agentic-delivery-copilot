"""The clocks: the system clock and the demo's simulated clock (AD-10, FR-67).

The system clock is the only place the copilot reads the wall clock.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Final

TICK: Final = timedelta(seconds=1)
"""How far the simulated clock moves at each reading."""


class SystemClock:
    """Tells the current UTC time."""

    def now(self) -> datetime:
        """Return the current time in UTC."""
        return datetime.now(UTC)


def _aware(moment: datetime) -> datetime:
    if moment.tzinfo is None or moment.utcoffset() is None:
        msg = "the simulated clock needs a time with a timezone"
        raise ValueError(msg)
    return moment


class SimulatedClock:
    """Tells a simulated time: the time set, then one second later at each reading.

    The demo sets it to each step's fixed time, so a step reads the same times, and so gets
    the same run IDs, whenever it runs.
    """

    def __init__(self, start: datetime) -> None:
        """Start at ``start``, which must carry a timezone."""
        self._current = _aware(start)

    def set(self, moment: datetime) -> None:
        """Make ``moment`` the next reading; it must carry a timezone."""
        self._current = _aware(moment)

    def now(self) -> datetime:
        """Return the current simulated time and move it on by one second."""
        moment = self._current
        self._current = moment + TICK
        return moment
