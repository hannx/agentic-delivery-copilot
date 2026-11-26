"""Injected clock: the generator never reads the wall clock."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Protocol


class Clock(Protocol):
    """Source of the current time."""

    def now(self) -> datetime:
        """Return the current time, timezone-aware."""
        ...


@dataclass(frozen=True)
class FixedClock:
    """A clock that always returns the same timezone-aware instant."""

    instant: datetime

    def __post_init__(self) -> None:
        """Refuse a naive datetime, so every generated time has a timezone."""
        if self.instant.tzinfo is None or self.instant.utcoffset() is None:
            msg = "FixedClock needs a timezone-aware datetime"
            raise ValueError(msg)

    def now(self) -> datetime:
        """Return the fixed instant."""
        return self.instant
