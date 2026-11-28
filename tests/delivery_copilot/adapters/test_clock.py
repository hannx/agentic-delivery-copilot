"""The system clock tells timezone-aware UTC time."""

from __future__ import annotations

from datetime import UTC, timedelta

from delivery_copilot.adapters.clock import SystemClock


def test_system_clock_returns_utc_time() -> None:
    now = SystemClock().now()
    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)
