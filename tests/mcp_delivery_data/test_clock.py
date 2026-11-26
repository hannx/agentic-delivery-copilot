"""Injected clock for the generator."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from mcp_delivery_data.clock import Clock, FixedClock


def test_fixed_clock_returns_its_instant() -> None:
    instant = datetime(2026, 3, 4, 12, 0, tzinfo=UTC)
    clock: Clock = FixedClock(instant)
    assert clock.now() == instant
    assert clock.now() == instant


def test_fixed_clock_refuses_a_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        FixedClock(datetime(2026, 3, 4, 12, 0))
