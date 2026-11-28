"""The system clock: the only place the copilot reads the wall clock (AD-10)."""

from __future__ import annotations

from datetime import UTC, datetime


class SystemClock:
    """Tells the current UTC time."""

    def now(self) -> datetime:
        """Return the current time in UTC."""
        return datetime.now(UTC)
