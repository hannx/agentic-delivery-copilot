"""The Data defects and Reopened Work Items partials render escaped, offline (FR-2, FR-16)."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import FactCitation, Signal
from delivery_contracts.work_items import WorkItem
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.compute import ComputeInputs, run_compute
from delivery_copilot.domain.compute_data_defects import COMPUTE
from delivery_copilot.domain.report_section_data_defects import SECTION as DEFECTS
from delivery_copilot.domain.report_section_reopened_work_items import SECTION as REOPENED
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
PROGRAM = Program(program_id="PRG-ERP", name="Test Program", start_date=date(2026, 3, 2), weeks=10)
HOSTILE = "<script>x</script>{{ 7*7 }}"


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _reopened_item() -> WorkItem:
    raw: dict[str, Any] = {
        "work_item_id": "FIN-1",
        "workstream_id": "WS-FIN",
        "title": f"Pack {HOSTILE}",
        "type": "Story",
        "owner_role": "Developer",
        "owner_id": "P-001",
        "logged_hours": [{"week": 6, "person_id": "P-001", "hours": "16"}],
        "status_history": [
            {"status": "Done", "changed_at": "2026-04-03T10:00:00+00:00"},
            {"status": "Reopened", "changed_at": "2026-04-06T10:00:00+00:00"},
        ],
        "created_at": "2026-03-02T10:00:00+00:00",
        "baseline_start": "2026-03-02",
        "baseline_due": "2026-03-20",
        "current_start": "2026-03-02",
        "current_due": "2026-03-20",
        "acceptance_criteria": [f"Criterion {HOSTILE}"],
        "requirement_links": [],
        "dependency_ids": [],
        "on_critical_path": False,
        "description": f"Changed {HOSTILE}",
    }
    return WorkItem.model_validate(raw)


def _html(
    config: ProgramConfig,
    work_items: tuple[WorkItem, ...] | None,
    extra_signals: tuple[Signal, ...] = (),
) -> str:
    datasets: dict[str, ValidationResult[ContractModel]] = {
        "program": ValidationResult(valid=(PROGRAM,), quarantined=()),
    }
    if work_items is not None:
        datasets["work_items"] = ValidationResult(valid=work_items, quarantined=())
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=8, datasets=datasets, gaps=())
    computed = run_compute(ComputeInputs(snapshot=snapshot, config=config), (COMPUTE,))
    computed = replace(computed, signals=computed.signals + extra_signals)
    record = RunRecord.from_snapshot(
        run_id="08-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    inputs = ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )
    report = build_run_report(inputs, (DEFECTS, REOPENED))
    return HtmlRunReportRenderer().render_run_report(report)


def test_defect_signals_and_the_reopened_list_are_shown_escaped(config: ProgramConfig) -> None:
    html = _html(config, (_reopened_item(),))
    assert "Data defects" in html
    assert "Reopened Work Items" in html
    assert "SIG-008-001" in html
    assert "Missing Estimate: Work Item FIN-1" in html
    assert "16.0" in html
    assert "<script>x</script>" not in html
    escaped = "&lt;script&gt;x&lt;/script&gt;{{ 7*7 }}"  # shown as text, never evaluated
    for text in (f"Pack {escaped}", f"Criterion {escaped}", f"Changed {escaped}"):
        assert text in html


def test_without_work_items_both_sections_say_why(config: ProgramConfig) -> None:
    html = _html(config, None)
    assert "Not computed: missing datasets: work_items" in html
    assert "Not listed: missing datasets: work_items" in html


def test_clean_data_shows_the_empty_texts(config: ProgramConfig) -> None:
    html = _html(config, ())
    assert "No data defect found by the code checks." in html
    assert "No delivered Work Item was reopened." in html


def test_a_skipped_step_still_shows_other_category_7_signals(config: ProgramConfig) -> None:
    drawdown = Signal(
        signal_id="SIG-008-001",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(workstream_ids=("WS-FIN",)),
        citations=(FactCitation(fact_id="contingency_unlinked.program"),),
        week=8,
        level=RiskLevel.LOW,
        description="Unlinked contingency drawdown: CD-018",
    )
    html = _html(config, None, (drawdown,))
    assert "Not computed: missing datasets: work_items" in html
    assert "SIG-008-001" in html
    assert "Unlinked contingency drawdown: CD-018" in html
