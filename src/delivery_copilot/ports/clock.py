"""Clock: where the current time comes from, so runs are reproducible (AD-10)."""

from __future__ import annotations

from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Tells the time."""

    def now(self) -> datetime:
        """Return the current time, timezone-aware."""
        ...
