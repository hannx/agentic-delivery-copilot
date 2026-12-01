"""The Signal status section: each Signal new, ongoing or closed against the previous final week."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import FactCitation, Signal
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.compute import ComputeFailure, ComputeResult
from delivery_copilot.domain.history import PreviousWeek, RunHistory, SignalStatus, TrackedSignal
from delivery_copilot.domain.report_section_signal_status import (
    ANALYST_NOTE,
    EMPTY_TEXT,
    FAILURE_NOTE,
    NO_PREVIOUS_TEXT,
    SECTION,
    SignalStatusRow,
)
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.run_signals import RunSignals
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)


def _inputs(
    repo_root: Path,
    history: RunHistory,
    computed: ComputeResult | None = None,
) -> ReportInputs:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=4, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="04-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    cost = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=cost,
        computed=computed or ComputeResult.empty(),
        history=history,
        run_signals=RunSignals(history=history, merged=(), code_signals=()),
    )


def _signal(signal_id: str, week: int, category: SignalCategory) -> Signal:
    return Signal(
        signal_id=signal_id,
        category=category,
        anchors=SignalAnchors(workstream_ids=("WS-INT",)),
        citations=(FactCitation(fact_id="burn_vs_plan.workstream.ws_int"),),
        week=week,
        level=RiskLevel.HIGH,
        description="WS-INT burns over plan",
    )


HISTORY = RunHistory(
    previous=PreviousWeek(run_id="03-20261120T090507Z", week=3, signals=(), figures=()),
    signals=(
        TrackedSignal(
            _signal("SIG-003-001", 4, SignalCategory.SYSTEMIC_OVERSPEND), SignalStatus.ONGOING
        ),
        TrackedSignal(_signal("SIG-004-001", 4, SignalCategory.DATA_QUALITY), SignalStatus.NEW),
        TrackedSignal(
            _signal("SIG-002-001", 3, SignalCategory.RISK_AND_STATUS), SignalStatus.CLOSED
        ),
    ),
)


def test_section_is_signal_status_first_on_the_page() -> None:
    assert SECTION.key == "signal_status"
    assert SECTION.title == "Signal status"
    assert SECTION.order == 100
    assert SECTION.datasets == ()


def test_each_signal_is_listed_with_its_status_and_first_detection_week(repo_root: Path) -> None:
    data = SECTION.build(_inputs(repo_root, HISTORY))
    assert data["rows"] == (
        SignalStatusRow(
            signal_id="SIG-003-001",
            status="ongoing",
            category="3 Systemic overspend",
            level="High",
            description="WS-INT burns over plan",
            first_detected_week=3,
        ),
        SignalStatusRow(
            "SIG-004-001", "new", "7 Data quality", "High", "WS-INT burns over plan", 4
        ),
        SignalStatusRow(
            "SIG-002-001", "closed", "5 Risk and status", "High", "WS-INT burns over plan", 2
        ),
    )
    assert data["counts"] == (("new", 1), ("ongoing", 1), ("closed", 1))
    assert data["comparison"] == "Compared with final week 3 (run 03-20261120T090507Z)."
    assert data["notes"] == ()


def test_without_a_previous_final_week_every_signal_is_new(repo_root: Path) -> None:
    data = SECTION.build(_inputs(repo_root, RunHistory()))
    assert data["comparison"] == NO_PREVIOUS_TEXT
    assert data["rows"] == ()
    assert data["empty_text"] == EMPTY_TEXT


def test_compute_failures_warn_that_a_closed_signal_may_only_lack_data(repo_root: Path) -> None:
    computed = ComputeResult(
        failures=(ComputeFailure(key="raid", status="skipped", reason="missing datasets: raid"),)
    )
    data = SECTION.build(_inputs(repo_root, HISTORY, computed))
    assert data["notes"] == (FAILURE_NOTE,)


def test_an_incomplete_analyst_warns_that_its_signals_may_be_missing(repo_root: Path) -> None:
    failed = AgentPartResult("finance", AgentRole.FINANCE_ANALYST, AgentPartStatus.FAILED)
    agents = AgentRunSummary(
        max_budget_usd=Decimal(5),
        cost=RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0)),
        parts=(failed,),
    )
    data = SECTION.build(replace(_inputs(repo_root, HISTORY), agents=agents))
    assert data["notes"] == (ANALYST_NOTE,)


def test_without_stored_signals_the_history_is_built_from_the_run(repo_root: Path) -> None:
    # The hand-made history is ignored: the section reads the run's Signals, built by code.
    inputs = replace(_inputs(repo_root, HISTORY), run_signals=None)
    data = SECTION.build(inputs)
    assert data["rows"] == ()
