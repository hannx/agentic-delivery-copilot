"""Milestones: baseline dates and forecasts moved by visible critical-path slips."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from delivery_contracts.work_items import StatusChange, WorkItemStatus, WorkItemType
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.milestones import MilestonePlan, forecast, plan_milestones
from mcp_delivery_data.work_items import WorkItemPlan

CALENDAR = ProgramCalendar(date(2026, 3, 2))


def _plan(
    *,
    baseline_end: int,
    actual_end: int,
    critical: bool = True,
    work_item_id: str = "FIN-101",
    start: int = 1,
) -> WorkItemPlan:
    created = datetime(2026, 3, 2, 8, 0, tzinfo=UTC)
    return WorkItemPlan(
        work_item_id=work_item_id,
        workstream_id="WS-FIN",
        title="Configure ledger",
        type=WorkItemType.TASK,
        severity=None,
        owner_role="Finance Workstream Lead",
        owner_id="P-001",
        estimate_hours=Decimal(20),
        logged_hours=(),
        status_history=(StatusChange(status=WorkItemStatus.TO_DO, changed_at=created),),
        created_at=created,
        start_week=start,
        baseline_end_week=baseline_end,
        actual_end_week=actual_end,
        acceptance_criteria=("Ledger posts",),
        requirement_links=("REQ-FIN-001",),
        on_critical_path=critical,
        calendar=CALENDAR,
    )


def test_five_milestones_with_baseline_fridays() -> None:
    milestones = plan_milestones(CALENDAR)
    assert [m.milestone_id for m in milestones] == ["MS-01", "MS-02", "MS-03", "MS-04", "MS-05"]
    assert [m.baseline_date for m in milestones] == [CALENDAR.friday(w) for w in (2, 4, 6, 8, 10)]


def test_forecast_is_baseline_without_slips() -> None:
    milestone = MilestonePlan("MS-02", "Core build complete", CALENDAR.friday(4))
    result = forecast(milestone, (_plan(baseline_end=3, actual_end=3),), 10)
    assert result.forecast_date == result.baseline_date == date(2026, 3, 27)
    assert result.penalty is None
    assert result.bonus is None


def test_forecast_moves_only_once_the_slip_is_visible() -> None:
    # Item due Fri 20 Mar (week 3) really ends Fri 3 Apr (week 5); milestone is Fri 27 Mar.
    milestone = MilestonePlan("MS-02", "Core build complete", CALENDAR.friday(4))
    plans = (_plan(baseline_end=3, actual_end=5),)
    assert forecast(milestone, plans, 2).forecast_date == date(2026, 3, 27)
    assert forecast(milestone, plans, 3).forecast_date == date(2026, 4, 3)


def test_forecast_follows_chained_critical_items() -> None:
    # FIN-101 weeks 1-2 slips to week 3; its successor FIN-102 then runs weeks 4-4 and
    # slips to week 5. The milestone (Fri 27 Mar) follows the successor's re-planned date.
    milestone = MilestonePlan("MS-02", "Core build complete", CALENDAR.friday(4))
    plans = (
        _plan(baseline_end=2, actual_end=3, work_item_id="FIN-101"),
        _plan(baseline_end=4, actual_end=5, work_item_id="FIN-102", start=4),
    )
    assert forecast(milestone, plans, 2).forecast_date == date(2026, 3, 27)
    assert forecast(milestone, plans, 3).forecast_date == date(2026, 3, 27)
    assert forecast(milestone, plans, 4).forecast_date == date(2026, 4, 3)


def test_forecast_takes_the_latest_known_due_date() -> None:
    milestone = MilestonePlan("MS-02", "Core build complete", CALENDAR.friday(4))
    plans = (
        _plan(baseline_end=2, actual_end=3, work_item_id="FIN-101"),
        _plan(baseline_end=4, actual_end=6, work_item_id="FIN-102"),
    )
    assert forecast(milestone, plans, 3).forecast_date == date(2026, 3, 27)
    assert forecast(milestone, plans, 4).forecast_date == date(2026, 4, 10)


def test_forecast_ignores_non_critical_and_later_items() -> None:
    milestone = MilestonePlan("MS-02", "Core build complete", CALENDAR.friday(4))
    plans = (
        _plan(baseline_end=3, actual_end=5, critical=False, work_item_id="FIN-101"),
        _plan(baseline_end=5, actual_end=7, work_item_id="FIN-102"),
    )
    assert forecast(milestone, plans, 10).forecast_date == date(2026, 3, 27)


def test_forecast_carries_penalty_and_bonus_terms() -> None:
    milestone = MilestonePlan(
        "MS-05", "Mock Cutover", CALENDAR.friday(10), Decimal("5000.00"), Decimal("2500.00")
    )
    result = forecast(milestone, (), 10)
    assert result.penalty == Decimal("5000.00")
    assert result.bonus == Decimal("2500.00")


def test_last_milestone_is_mock_cutover() -> None:
    milestones = plan_milestones(CALENDAR)
    assert milestones[-1].name == "Mock Cutover"
    assert milestones[3].name == "User acceptance test complete"


def test_an_early_replan_moves_the_forecast_from_its_week() -> None:
    plan = replace(_plan(baseline_end=10, actual_end=12, start=8), slip_known_week=6)
    milestone = MilestonePlan("MS-05", "Mock Cutover", CALENDAR.friday(10))
    assert forecast(milestone, (plan,), 5).forecast_date == CALENDAR.friday(10)
    assert forecast(milestone, (plan,), 6).forecast_date == CALENDAR.friday(10) + timedelta(weeks=2)
