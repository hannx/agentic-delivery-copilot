"""The Signal status and Trends partials render escaped, offline (FR-73)."""

from __future__ import annotations

import re
import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.facts import FactUnit
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.history import (
    KeyFigure,
    PreviousWeek,
    RunHistory,
    SignalStatus,
    TrackedSignal,
)
from delivery_copilot.domain.report_section_signal_status import SECTION as STATUS
from delivery_copilot.domain.report_section_trends import SECTION as TRENDS
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.run_signals import RunSignals
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
HOSTILE = "<script>x</script>{{ 7*7 }}"


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _page(config: ProgramConfig, history: RunHistory) -> str:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=4, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="04-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    inputs = ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        history=history,
        run_signals=RunSignals(history=history, merged=(), code_signals=()),
    )
    report = build_run_report(inputs, (STATUS, TRENDS))
    return HtmlRunReportRenderer().render_run_report(report)


def _section(page: str, key: str) -> str:
    part = page[page.index(f'id="section-{key}"') :]
    return part[: part.index("</section>")]


def _signal(description: str) -> Signal:
    return Signal(
        signal_id="SIG-003-002",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=("WI-1",)),
        citations=(WorkItemCitation(work_item_id="WI-1"),),
        week=4,
        level=RiskLevel.LOW,
        description=description,
    )


def test_signal_status_and_trends_render_with_escaped_text(config: ProgramConfig) -> None:
    previous = PreviousWeek(
        run_id="03-20261120T090507Z",
        week=3,
        signals=(),
        figures=(KeyFigure("cpi.program", Decimal("0.9"), FactUnit.RATIO, None),),
    )
    history = RunHistory(
        previous=previous,
        signals=(TrackedSignal(_signal(f"Defect {HOSTILE}"), SignalStatus.ONGOING),),
    )
    page = _page(config, history)
    status = _section(page, "signal_status")
    assert "<td><strong>SIG-003-002</strong></td><td" in status
    assert ">ongoing</td>" in status
    assert "week 3" in status
    assert "0 new, 1 ongoing, 0 closed." in status
    assert "<script>" not in page
    assert "&lt;script&gt;" in status
    trends = _section(page, "trends")
    assert "Week 4 against final week 3 (run 03-20261120T090507Z)." in trends
    assert "<tr><td>Cost Performance Index (CPI)</td>" in trends
    assert (
        '<td class="num">0.9000</td><td class="num">Not defined</td><td class="num"></td>' in trends
    )
    assert re.search(r"https?:|//|@import|url\(", page) is None


def test_first_week_shows_no_signals_and_no_trends(config: ProgramConfig) -> None:
    page = _page(config, RunHistory())
    assert "No previous final week: every Signal is new." in _section(page, "signal_status")
    assert "No Signals: none raised this week" in _section(page, "signal_status")
    assert "No previous final week: no trends yet." in _section(page, "trends")
