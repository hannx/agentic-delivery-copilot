"""Earned Value Management and Earned Schedule formulas (FR-14).

Pure functions on Planned Value (PV), Earned Value (EV), Actual Cost (AC) and EAC, unrounded:
rounding happens once, when a fact is shown (``domain.facts.resolve_fact``). The formulas
follow the answer key generator, which is the independent check (G-8):

- Cost Variance CV = EV - AC; Schedule Variance SV = EV - PV.
- CPI = EV / AC, undefined without EV or AC; SPI = EV / PV, undefined without PV.
- ETC = EAC - AC, only when EAC is defined.
- Earned Schedule (ES), after Lipke, "Schedule is Different", The Measurable News, March 2003:
  with the scope's cumulative PV C(0) = 0, C(1), ..., C(n) over its whole plan, let C be the
  last week with C(C) <= EV; ES = C + (EV - C(C)) / (C(C+1) - C(C)), and ES = n once EV
  reaches the total plan.
- SV(t) = ES - AT and SPI(t) = ES / AT, with the actual time AT = the run's week.

Near completion money SV tends to 0 and SPI to 1 even for a late project, because PV stops
growing; SV(t) and SPI(t) keep measuring the slip in time, so schedule Signals use them.

One departure from the generator: a scope with no Planned Value schedule at all has no
Earned Schedule (``None``), where the generator gives 0, which would show a false slip.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from decimal import Decimal
from typing import Final

from delivery_contracts.finance import PlannedValueEntry

ZERO: Final = Decimal(0)


def cost_variance(earned: Decimal, cost: Decimal) -> Decimal:
    """Return CV = EV - AC."""
    return earned - cost


def schedule_variance(earned: Decimal, planned: Decimal) -> Decimal:
    """Return SV = EV - PV (in money)."""
    return earned - planned


def cost_performance_index(earned: Decimal, cost: Decimal) -> Decimal | None:
    """Return CPI = EV / AC; None without Earned Value or Actual Cost."""
    if not earned or not cost:
        return None
    return earned / cost


def schedule_performance_index(earned: Decimal, planned: Decimal) -> Decimal | None:
    """Return SPI = EV / PV (in money); None without Planned Value."""
    if not planned:
        return None
    return earned / planned


def estimate_to_complete(eac: Decimal | None, cost: Decimal) -> Decimal | None:
    """Return ETC = EAC - AC; None when EAC is not defined."""
    if eac is None:
        return None
    return eac - cost


def cumulative_planned_value(
    plan: Iterable[PlannedValueEntry], work_item_ids: Collection[str]
) -> tuple[Decimal, ...]:
    """Return the scope's cumulative Planned Value C(0) = 0, C(1), ..., C(n).

    ``n`` is the last week the scope's plan has an entry in; a scope without a plan gives
    ``(0,)`` alone.
    """
    by_week: defaultdict[int, Decimal] = defaultdict(lambda: ZERO)
    for entry in plan:
        if entry.work_item_id in work_item_ids:
            by_week[entry.week] += entry.planned_value
    cumulative = [ZERO]
    for week in range(1, max(by_week, default=0) + 1):
        cumulative.append(cumulative[-1] + by_week[week])
    return tuple(cumulative)


def earned_schedule(cumulative: tuple[Decimal, ...], earned: Decimal) -> Decimal | None:
    """Return the Earned Schedule in weeks (Lipke 2003), unrounded; None without a plan.

    Args:
        cumulative: The scope's cumulative Planned Value, C(0) = 0 to C(n), as given by
            :func:`cumulative_planned_value`.
        earned: The scope's Earned Value.
    """
    last_week = len(cumulative) - 1
    if last_week < 1:
        return None
    covered = max(week for week, total in enumerate(cumulative) if total <= earned)
    if covered == last_week:
        return Decimal(last_week)
    step = cumulative[covered + 1] - cumulative[covered]
    return covered + (earned - cumulative[covered]) / step


def schedule_variance_time(earned_schedule_weeks: Decimal, week: int) -> Decimal:
    """Return SV(t) = ES - AT in weeks; negative when behind schedule."""
    return earned_schedule_weeks - week


def spi_time(earned_schedule_weeks: Decimal, week: int) -> Decimal:
    """Return SPI(t) = ES / AT; below 1 when behind schedule."""
    return earned_schedule_weeks / week


def is_behind_schedule(variance_time: Decimal, threshold_weeks: Decimal) -> bool:
    """Whether SV(t) shows a slip of at least ``threshold_weeks``: SV(t) <= -threshold."""
    return variance_time <= -threshold_weeks
