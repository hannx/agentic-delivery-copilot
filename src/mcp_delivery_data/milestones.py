"""Milestones: five contractual dates and their forecasts as re-planned each week."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from delivery_contracts.context import Milestone
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.work_items import WorkItemPlan, current_due_at

MILESTONE_WEEKS: tuple[tuple[str, int], ...] = (
    ("Solution design sign-off", 2),
    ("Core build complete", 4),
    ("System integration test complete", 6),
    ("User acceptance test complete", 8),
    ("Go-live readiness", 10),
)
"""Milestone names and the Program week whose Friday is their baseline date."""


@dataclass(frozen=True)
class MilestonePlan:
    """A Milestone's fixed identity, baseline date and contract terms (penalty, bonus)."""

    milestone_id: str
    name: str
    baseline_date: date
    penalty: Decimal | None = None
    bonus: Decimal | None = None


def plan_milestones(calendar: ProgramCalendar) -> tuple[MilestonePlan, ...]:
    """Return the five Milestones with baseline dates on the Fridays of their weeks."""
    return tuple(
        MilestonePlan(f"MS-{number:02d}", name, calendar.friday(week))
        for number, (name, week) in enumerate(MILESTONE_WEEKS, start=1)
    )


def forecast(milestone: MilestonePlan, plans: Iterable[WorkItemPlan], week: int) -> Milestone:
    """Return the Milestone as forecast at the end of ``week``.

    The forecast is the later of the baseline and the latest due date, as re-planned
    that week, among critical-path Work Items whose baseline due date is on or before the
    baseline. Penalty and bonus are the Milestone's contract terms.
    """
    due_dates = (
        current_due_at(plan, week)
        for plan in plans
        if plan.on_critical_path and plan.baseline_due <= milestone.baseline_date
    )
    return Milestone(
        milestone_id=milestone.milestone_id,
        name=milestone.name,
        baseline_date=milestone.baseline_date,
        forecast_date=max((milestone.baseline_date, *due_dates)),
        penalty=milestone.penalty,
        bonus=milestone.bonus,
    )
