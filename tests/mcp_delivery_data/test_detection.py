"""Detection rules over rendered snapshots: hand-checked examples for every rule."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from delivery_contracts.answer_key import ExpectedEvmFigures, ExpectedFinanceFigures
from delivery_contracts.context import (
    Dependency,
    DependencyProviderType,
    DependencyStatus,
    MasterDataTable,
    Milestone,
    ReadinessStatus,
)
from delivery_contracts.finance import ContingencyDrawdown, ContingencyReserve, Contract
from delivery_contracts.program import Program, StaffingRecord
from delivery_contracts.transcripts import Participant, Transcript, Utterance
from delivery_contracts.work_items import (
    StatusChange,
    WeeklyHours,
    WorkItem,
    WorkItemSeverity,
    WorkItemStatus,
    WorkItemType,
)
from mcp_delivery_data.context_data import ContextSnapshot
from mcp_delivery_data.detection import (
    all_done_week,
    blocked_critical_dependency_weeks,
    due_past_at_creation_weeks,
    duplicate_groups,
    first_overspend_week,
    first_status_weeks,
    hours_after_close_weeks,
    late_milestone_weeks,
    local_burn_weeks,
    missing_estimate_weeks,
    open_bug_count_week,
    overspend_weeks,
    readiness_at_risk_week,
    unlinked_drawdown_weeks,
    utterance_weeks,
    week_of,
    workstream_burn,
    wrong_work_item_weeks,
)
from mcp_delivery_data.finance import FinanceSnapshot
from mcp_delivery_data.snapshots import Snapshot

START = date(2026, 3, 2)
PROGRAM = Program(program_id="PRG-ERP", name="Test Program", start_date=START, weeks=10)


def _at(week: int, weekday: int = 0, hour: int = 9) -> datetime:
    day = START + timedelta(weeks=week - 1, days=weekday)
    return datetime(day.year, day.month, day.day, hour, tzinfo=UTC)


def _friday(week: int) -> date:
    return START + timedelta(weeks=week - 1, days=4)


def _item(
    work_item_id: str,
    *,
    workstream_id: str = "WS-SCM",
    title: str | None = None,
    estimate: str | None = "10",
    hours: tuple[tuple[int, str, str], ...] = (),
    history: tuple[tuple[WorkItemStatus, datetime], ...] = (),
    created: datetime | None = None,
    due_week: int = 3,
    current_due: date | None = None,
    item_type: WorkItemType = WorkItemType.TASK,
    critical: bool = False,
    criteria: tuple[str, ...] = ("Works",),
) -> WorkItem:
    created = created or _at(1, 0, 8)
    return WorkItem(
        work_item_id=work_item_id,
        workstream_id=workstream_id,
        title=title or f"Title of {work_item_id}",
        type=item_type,
        severity=WorkItemSeverity.LOW if item_type is WorkItemType.BUG else None,
        owner_role="Data Analyst",
        owner_id="P-001",
        estimate_hours=None if estimate is None else Decimal(estimate),
        logged_hours=tuple(WeeklyHours(week=w, person_id=p, hours=Decimal(h)) for w, p, h in hours),
        status_history=(
            StatusChange(status=WorkItemStatus.TO_DO, changed_at=created),
            *(StatusChange(status=s, changed_at=t) for s, t in history),
        ),
        created_at=created,
        baseline_start=START,
        baseline_due=_friday(due_week),
        current_start=START,
        current_due=current_due or _friday(due_week),
        acceptance_criteria=criteria,
        requirement_links=(),
        dependency_ids=(),
        on_critical_path=critical,
    )


def _view(
    week: int,
    *,
    items: tuple[WorkItem, ...] = (),
    milestones: tuple[Milestone, ...] = (),
    dependencies: tuple[Dependency, ...] = (),
    tables: tuple[MasterDataTable, ...] = (),
    staffing: tuple[StaffingRecord, ...] = (),
    drawdowns: tuple[ContingencyDrawdown, ...] = (),
    transcripts: tuple[Transcript, ...] = (),
) -> Snapshot:
    return Snapshot(
        week=week,
        program=PROGRAM,
        workstreams=(),
        people=(),
        work_items=items,
        staffing=staffing,
        milestones=milestones,
        finance=FinanceSnapshot(
            contract=Contract(
                contract_id="CTR-001",
                program_id="PRG-ERP",
                contract_value=Decimal(1000),
                currency="EUR",
                planned_margin=Decimal(100),
                signed_on=START,
            ),
            rate_card=(),
            workstream_budgets=(),
            planned_value=(),
            contingency_reserve=ContingencyReserve(program_id="PRG-ERP", amount=Decimal(100)),
            contingency_drawdowns=drawdowns,
            milestone_payments=(),
            change_requests=(),
        ),
        context=ContextSnapshot(tables, (), (), (), dependencies),
        transcripts=transcripts,
    )


def _evm(scope_id: str, planned: str, actual: str) -> ExpectedEvmFigures:
    zero = Decimal(0)
    return ExpectedEvmFigures(
        scope_id=scope_id,
        planned_value=Decimal(planned),
        earned_value=zero,
        actual_cost=Decimal(actual),
        budget_at_completion=Decimal(10000),
        burn_hours=zero,
        cost_variance=zero,
        schedule_variance=zero,
        cpi=None,
        spi=None,
        eac=None,
        etc=None,
        vac=None,
        tcpi=None,
        earned_schedule=zero,
        schedule_variance_time=zero,
        spi_time=zero,
    )


def _figures(week: int, *evm: ExpectedEvmFigures) -> ExpectedFinanceFigures:
    zero = Decimal(0)
    return ExpectedFinanceFigures(
        week=week,
        planned_margin=zero,
        forecast_margin=None,
        margin_vs_plan=None,
        contingency_used=zero,
        contingency_remaining=zero,
        penalty_exposure=zero,
        bonus_at_risk=zero,
        evm=evm,
    )


def test_week_of_counts_from_the_program_start() -> None:
    assert week_of(START, _at(1, 0, 0)) == 1
    assert week_of(START, _at(1, 6, 23)) == 1
    assert week_of(START, _at(4, 2, 10)) == 4


def test_workstream_burn_is_actual_cost_over_planned_value() -> None:
    figures = _figures(1, _evm("WS-INT", "1000", "1160"), _evm("WS-FIN", "0", "10"))
    assert workstream_burn(figures, "WS-INT") == Decimal("1.16")
    assert workstream_burn(figures, "WS-FIN") is None


def test_overspend_is_the_first_week_burn_is_above_115_percent() -> None:
    weeks = [
        _figures(1, _evm("WS-INT", "1000", "1100"), _evm("WS-FIN", "1000", "1150")),
        _figures(2, _evm("WS-INT", "2000", "2301"), _evm("WS-FIN", "2000", "2300")),
        _figures(3, _evm("WS-INT", "3000", "3000"), _evm("WS-FIN", "3000", "3000")),
    ]
    # 2301 / 2000 = 1.1505 is over; exactly 1.15 is not.
    assert overspend_weeks(weeks, ("WS-INT", "WS-FIN")) == {"WS-INT": 2}
    assert first_overspend_week(weeks, "WS-INT", 1) == 2
    assert first_overspend_week(weeks, "WS-INT", 3) is None


def test_local_burn_is_the_first_week_hours_reach_one_and_a_half_estimates() -> None:
    views = [
        _view(1, items=(_item("SCM-101", hours=((1, "P-001", "14"),)),)),
        _view(2, items=(_item("SCM-101", hours=((1, "P-001", "14"), (2, "P-001", "1"))),)),
        _view(3, items=(_item("SCM-102", estimate=None, hours=((3, "P-001", "40"),)),)),
    ]
    # 14 < 15; 15 >= 1.5 x 10. No Estimate: never local burn.
    assert local_burn_weeks(views) == {"SCM-101": 2}


def _milestone(forecast_week: int) -> Milestone:
    return Milestone(
        milestone_id="MS-05",
        name="Mock Cutover",
        baseline_date=_friday(10),
        forecast_date=_friday(forecast_week),
        penalty=Decimal(100),
    )


def test_late_milestone_is_the_first_week_its_forecast_passes_the_baseline() -> None:
    views = [_view(w, milestones=(_milestone(12 if w >= 6 else 10),)) for w in (4, 5, 6, 7)]
    assert late_milestone_weeks(views) == {"MS-05": 6}


def _dependency(status: DependencyStatus, work_item_id: str) -> Dependency:
    return Dependency(
        dependency_id="DEP-01",
        description="Client provides the extract",
        owner_role="Data Migration Specialist",
        provider_type=DependencyProviderType.CLIENT,
        needed_by=_friday(7),
        status=status,
        work_item_ids=(work_item_id,),
        milestone_id="MS-05",
    )


def test_blocked_dependency_counts_only_when_it_names_a_critical_work_item() -> None:
    critical = _item("INT-101", critical=True)
    plain = _item("INT-102")
    views = [
        _view(
            3,
            items=(critical, plain),
            dependencies=(_dependency(DependencyStatus.OPEN, "INT-101"),),
        ),
        _view(
            4,
            items=(critical, plain),
            dependencies=(_dependency(DependencyStatus.BLOCKED, "INT-101"),),
        ),
    ]
    assert blocked_critical_dependency_weeks(views) == {"DEP-01": 4}
    other = [
        _view(
            4,
            items=(critical, plain),
            dependencies=(_dependency(DependencyStatus.BLOCKED, "INT-102"),),
        )
    ]
    assert blocked_critical_dependency_weeks(other) == {}


def _table(table_id: str, pct: int) -> MasterDataTable:
    status = (
        ReadinessStatus.READY
        if pct == 100
        else ReadinessStatus.NOT_STARTED
        if pct == 0
        else ReadinessStatus.IN_PROGRESS
    )
    return MasterDataTable(
        table_id=table_id,
        name=f"Table {table_id}",
        owner_role="Data Analyst",
        critical=True,
        readiness_pct=Decimal(pct),
        readiness_status=status,
    )


def test_readiness_at_risk_projects_the_last_two_weeks_to_week_six() -> None:
    # Stalled table: 33, 36, 39 -> week 3 projects 39 + 3 x 3 = 48 < 100: at risk in week 3.
    stalled = (33, 36, 39)
    # Linear table: 25, 50, 75 -> week 3 projects 75 + 25 x 3 = 150: fine.
    linear = (25, 50, 75)
    views = [
        _view(w, tables=(_table("MD-02", stalled[w - 1]), _table("MD-03", linear[w - 1])))
        for w in (1, 2, 3)
    ]
    assert readiness_at_risk_week(views) == 3
    assert readiness_at_risk_week(views[:2]) is None


def test_readiness_needs_two_weeks_of_progress() -> None:
    # Started in week 2: at week 3 it was still at 0 two weeks before, so it is not judged.
    pct = (0, 10, 20)
    views = [_view(w, tables=(_table("MD-02", pct[w - 1]),)) for w in (1, 2, 3)]
    assert readiness_at_risk_week(views) is None
    # Exactly on track: 75 + 25 x 1 = 100 at week 5 is not at risk.
    on_track = (0, 0, 25, 50, 75)
    views = [_view(w, tables=(_table("MD-04", on_track[w - 1]),)) for w in range(1, 6)]
    assert readiness_at_risk_week(views) is None


def test_first_status_weeks_finds_reopened_and_blocked() -> None:
    reopened = _item(
        "FIN-101",
        history=((WorkItemStatus.DONE, _at(3, 4, 16)), (WorkItemStatus.REOPENED, _at(5, 0, 10))),
    )
    views = [
        _view(
            4, items=(reopened.model_copy(update={"status_history": reopened.status_history[:2]}),)
        ),
        _view(5, items=(reopened,)),
    ]
    assert first_status_weeks(views, WorkItemStatus.REOPENED) == {"FIN-101": 5}
    assert first_status_weeks(views, WorkItemStatus.BLOCKED) == {}


def _bug(work_item_id: str, done_week: int | None) -> WorkItem:
    history = () if done_week is None else ((WorkItemStatus.DONE, _at(done_week, 4, 16)),)
    return _item(work_item_id, workstream_id="WS-FIN", item_type=WorkItemType.BUG, history=history)


def test_open_bug_count_week_and_all_done_week() -> None:
    week_5 = tuple(_bug(f"FIN-1{n:02d}", None) for n in range(3))
    week_6 = (*week_5, _bug("FIN-199", None))
    views = [_view(5, items=week_5), _view(6, items=week_6)]
    assert open_bug_count_week(views, "WS-FIN", 4) == 6
    assert open_bug_count_week(views, "WS-FIN", 5) is None
    closed = [
        _view(7, items=(_bug("FIN-100", 7), _bug("FIN-101", None))),
        _view(8, items=(_bug("FIN-100", 7), _bug("FIN-101", 8))),
    ]
    assert all_done_week(closed, ("FIN-100", "FIN-101")) == 8
    assert all_done_week(closed[:1], ("FIN-100", "FIN-101")) is None


def test_duplicates_share_normalised_title_and_criteria_in_one_workstream() -> None:
    original = _item("SCM-101", title="Configure supplier master")
    copy = _item("SCM-140", title="configure  Supplier master", created=_at(3, 0, 11))
    other_criteria = _item("SCM-141", title="Configure supplier master ", criteria=("Other",))
    other_workstream = _item("TST-150", workstream_id="WS-TST", title="Configure supplier master")
    views = [
        _view(2, items=(original, other_criteria, other_workstream)),
        _view(3, items=(original, copy, other_criteria, other_workstream)),
    ]
    assert duplicate_groups(views) == [(("SCM-101", "SCM-140"), 3)]


def test_missing_estimate_and_due_past_at_creation() -> None:
    no_estimate = _item("TST-120", estimate=None, created=_at(4, 1, 10), due_week=6)
    past = _item("TST-121", created=_at(5, 1, 10), due_week=4)
    replanned = _item("TST-122", created=_at(5, 1, 10), due_week=4, current_due=_friday(6))
    views = [_view(4, items=(no_estimate,)), _view(5, items=(no_estimate, past, replanned))]
    assert missing_estimate_weeks(views) == {"TST-120": 4}
    assert due_past_at_creation_weeks(views) == {"TST-121": 5}


def test_hours_after_close() -> None:
    done = ((WorkItemStatus.DONE, _at(4, 4, 16)),)
    closed = _item("SCM-110", history=done, hours=((4, "P-001", "8"),))
    later = _item("SCM-110", history=done, hours=((4, "P-001", "8"), (5, "P-001", "3")))
    reopened = _item(
        "SCM-111",
        history=(*done, (WorkItemStatus.REOPENED, _at(5, 0, 10))),
        hours=((5, "P-001", "3"),),
    )
    views = [_view(4, items=(closed, reopened)), _view(5, items=(later, reopened))]
    assert hours_after_close_weeks(views) == {"SCM-110": 5}


def _staff(person_id: str, workstream_id: str, week: int) -> StaffingRecord:
    return StaffingRecord(
        week=week,
        workstream_id=workstream_id,
        person_id=person_id,
        role="Data Analyst",
        allocation=Decimal(1),
        absence_days=Decimal(0),
    )


def test_hours_on_a_work_item_of_another_workstream() -> None:
    item = _item("SCM-130", hours=((6, "P-001", "20"), (7, "P-009", "40")))
    staffing = (_staff("P-001", "WS-SCM", 7), _staff("P-009", "WS-FIN", 7))
    views = [_view(7, items=(item,), staffing=staffing)]
    assert wrong_work_item_weeks(views) == {"SCM-130": 7}


def test_unlinked_drawdown() -> None:
    drawdowns = (
        ContingencyDrawdown(
            drawdown_id="CD-001", week=3, amount=Decimal(10), reason="Approved", work_item_id=None
        ),
        ContingencyDrawdown(
            drawdown_id="CD-002", week=4, amount=Decimal(10), reason="Overrun", work_item_id="X-1"
        ),
    )
    views = [_view(3, drawdowns=drawdowns[:1]), _view(4, drawdowns=drawdowns)]
    assert unlinked_drawdown_weeks(views) == {"CD-001": 3}


def _transcript(transcript_id: str, week: int, count: int) -> Transcript:
    return Transcript(
        transcript_id=transcript_id,
        week=week,
        held_at=_at(week, 1, 15),
        participants=(Participant(speaker_id="P-018", role="Integration Architect"),),
        utterances=tuple(
            Utterance(utterance_id=f"{transcript_id}-U{n:02d}", speaker_id="P-018", text="Hello.")
            for n in range(1, count + 1)
        ),
    )


def test_utterance_week_is_the_first_snapshot_that_holds_it() -> None:
    first, second = _transcript("TR-01-3", 1, 2), _transcript("TR-02-3", 2, 1)
    # A meeting of week 2 that reaches the data only in week 3's snapshot counts from week 3.
    late = _transcript("TR-02-4", 2, 1)
    views = [
        _view(1, transcripts=(first,)),
        _view(2, transcripts=(first, second)),
        _view(3, transcripts=(first, second, late)),
    ]
    assert utterance_weeks(views) == {
        "TR-01-3-U01": 1,
        "TR-01-3-U02": 1,
        "TR-02-3-U01": 2,
        "TR-02-4-U01": 3,
    }
    assert utterance_weeks([]) == {}
