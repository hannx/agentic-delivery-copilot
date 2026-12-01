"""The Trends section: key figures against the previous final week, rounded only for display."""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.compute_finance import DATASETS
from delivery_copilot.domain.history import KeyFigure, PreviousWeek, RunHistory
from delivery_copilot.domain.report_section_trends import (
    NO_PREVIOUS_TEXT,
    NOT_DEFINED_TEXT,
    SECTION,
    TrendLine,
)
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)


def _fact(identifier: str, value: str, unit: FactUnit) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": Decimal(value),
            "unit": unit,
            "currency": "EUR" if unit is FactUnit.MONEY else None,
            "sources": (SourceReference(dataset="contract"),),
        }
    )


def _inputs(repo_root: Path, history: RunHistory, *facts: Fact) -> ReportInputs:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=4, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="04-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    registry = FactRegistry()
    for fact in facts:
        registry.add(fact)
    cost = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=cost,
        computed=ComputeResult(registry=registry),
        history=history,
    )


PREVIOUS = PreviousWeek(
    run_id="03-20261120T090507Z",
    week=3,
    signals=(),
    figures=(
        KeyFigure("margin_vs_plan.program", Decimal("-100.004"), FactUnit.MONEY, "EUR"),
        KeyFigure("burn_vs_plan.workstream.ws_int", Decimal("0.1"), FactUnit.PERCENT, None),
        KeyFigure("cpi.program", Decimal("0.95"), FactUnit.RATIO, None),
    ),
)


def test_section_is_trends_after_signal_status_reading_the_finance_data() -> None:
    assert SECTION.key == "trends"
    assert SECTION.title == "Trends against the previous final week"
    assert SECTION.order == 150
    assert SECTION.datasets == DATASETS


def test_without_a_previous_final_week_there_are_no_trends_yet(repo_root: Path) -> None:
    data = SECTION.build(_inputs(repo_root, RunHistory()))
    assert data["message"] == NO_PREVIOUS_TEXT == "No previous final week: no trends yet."
    assert data["rows"] == ()


def test_rows_show_previous_current_and_change_rounded_only_for_display(repo_root: Path) -> None:
    inputs = _inputs(
        repo_root,
        RunHistory(previous=PREVIOUS),
        _fact("margin_vs_plan.program", "-250.0049", FactUnit.MONEY),
        _fact("burn_vs_plan.workstream.ws_int", "0.125", FactUnit.PERCENT),
    )
    data = SECTION.build(inputs)
    assert data["message"] is None
    assert data["comparison"] == "Week 4 against final week 3 (run 03-20261120T090507Z)."
    rows = data["rows"]
    assert isinstance(rows, tuple)
    by_label = {row.label: row for row in rows}
    assert by_label["Margin vs Plan"] == TrendLine(
        label="Margin vs Plan", previous="EUR -100.00", current="EUR -250.00", change="EUR -150.00"
    )
    assert by_label["Burn vs plan, WS-INT Integrations"] == TrendLine(
        label="Burn vs plan, WS-INT Integrations",
        previous="10.0%",
        current="12.5%",
        change="+2.5 pp",
    )
    assert by_label["Cost Performance Index (CPI)"] == TrendLine(
        label="Cost Performance Index (CPI)",
        previous="0.9500",
        current=NOT_DEFINED_TEXT,
        change=None,
    )
    assert by_label["Earned Value (EV)"].previous == NOT_DEFINED_TEXT
    assert rows[0].label == "Margin vs Plan"


def test_each_week_is_shown_in_its_own_unit_and_currency(repo_root: Path) -> None:
    previous = PreviousWeek(
        run_id="03-20261120T090507Z",
        week=3,
        signals=(),
        figures=(KeyFigure("eac.program", Decimal("1"), FactUnit.MONEY, "USD"),),
    )
    inputs = _inputs(
        repo_root, RunHistory(previous=previous), _fact("eac.program", "2", FactUnit.MONEY)
    )
    rows = SECTION.build(inputs)["rows"]
    assert isinstance(rows, tuple)
    [eac] = [row for row in rows if row.label == "Forecast at completion (EAC)"]
    assert eac == TrendLine(
        label="Forecast at completion (EAC)", previous="USD 1.00", current="EUR 2.00", change=None
    )
