"""The system clock tells timezone-aware UTC time."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import pytest

from delivery_copilot.adapters.clock import SimulatedClock, SystemClock


def test_system_clock_returns_utc_time() -> None:
    now = SystemClock().now()
    assert now.tzinfo is UTC
    assert now.utcoffset() == timedelta(0)


def test_simulated_clock_starts_at_the_time_set_and_ticks_one_second_per_reading() -> None:
    start = datetime(2026, 3, 30, 9, tzinfo=UTC)
    clock = SimulatedClock(start)
    assert [clock.now() for _ in range(3)] == [start + timedelta(seconds=n) for n in range(3)]


def test_simulated_clock_can_be_set_to_a_step_time() -> None:
    clock = SimulatedClock(datetime(2026, 3, 30, 9, tzinfo=UTC))
    clock.now()
    step = datetime(2026, 4, 6, 9, tzinfo=UTC)
    clock.set(step)
    assert clock.now() == step
    assert clock.now() == step + timedelta(seconds=1)


def test_simulated_clock_refuses_a_time_without_a_timezone() -> None:
    with pytest.raises(ValueError, match="timezone"):
        SimulatedClock(datetime(2026, 3, 30, 9))
