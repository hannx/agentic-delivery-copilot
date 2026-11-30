"""Run Report section RAID: each code-detected category 5 Signal, or why there is none."""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import FactCitation, Signal, WorkItemCitation
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.compute import ComputeFailure, ComputeResult
from delivery_copilot.domain.compute_raid import DATASETS
from delivery_copilot.domain.report_section_raid import NO_SIGNAL_TEXT, SECTION, RaidSignalRow
from delivery_copilot.domain.risk import EvidenceSourceType
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
DESCRIPTION = (
    "Dependency DEP-01 is Blocked on the critical path (Work Items INT-819) for Milestone "
    "MS-05: Risk Score 20 = likelihood 4 \N{MULTIPLICATION SIGN} impact 5, Critical. "
    "Impact anchor: milestone penalty and bonus at stake, 3.0% of contract value."
)
RAID_SIGNAL = Signal(
    signal_id="SIG-005-001",
    category=SignalCategory.RISK_AND_STATUS,
    anchors=SignalAnchors(
        dependency_ids=("DEP-01",), work_item_ids=("INT-819",), milestone_ids=("MS-05",)
    ),
    citations=(
        WorkItemCitation(work_item_id="INT-819"),
        FactCitation(fact_id="contract_value.program"),
    ),
    week=5,
    level=RiskLevel.CRITICAL,
    description=DESCRIPTION,
)
OVERSPEND_SIGNAL = Signal(
    signal_id="SIG-005-002",
    category=SignalCategory.SYSTEMIC_OVERSPEND,
    anchors=SignalAnchors(workstream_ids=("WS-INT",)),
    citations=(FactCitation(fact_id="burn_vs_plan.workstream.ws_int"),),
    week=5,
    level=RiskLevel.HIGH,
    description="Workstream WS-INT cost burn is more than 15% over plan to date",
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(config: ProgramConfig, computed: ComputeResult) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=5, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="05-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )


# Any: section data is a mapping of plain values the partial reads by name.
def _data(config: ProgramConfig, computed: ComputeResult) -> dict[str, Any]:
    return dict(SECTION.build(_inputs(config, computed)))


def _html(config: ProgramConfig, computed: ComputeResult) -> str:
    report = build_run_report(_inputs(config, computed), (SECTION,))
    html = HtmlRunReportRenderer().render_run_report(report)
    return html[html.index('id="section-raid"') :]


def test_the_section_is_raid_at_order_500_reading_the_compute_datasets() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == ("raid", "RAID", 500)
    assert SECTION.datasets == DATASETS


def test_each_category_5_signal_is_shown_with_anchors_and_evidence_strength(
    config: ProgramConfig,
) -> None:
    data = _data(config, ComputeResult(signals=(RAID_SIGNAL, OVERSPEND_SIGNAL)))
    assert data["note"] is None
    [row] = data["signals"]
    assert isinstance(row, RaidSignalRow)
    assert (row.signal_id, row.level, row.description) == ("SIG-005-001", "Critical", DESCRIPTION)
    assert row.anchors == (
        ("Dependency", "DEP-01"),
        ("Work Item", "INT-819"),
        ("Milestone", "MS-05"),
    )
    assert row.evidence.independent_citations == 2
    assert row.evidence.source_types == (EvidenceSourceType.WORK_ITEM, EvidenceSourceType.FACT)
    assert (row.evidence.corroborating, row.evidence.contradicting) == (2, 0)


def test_without_a_signal_the_section_says_there_is_no_blocked_dependency(
    config: ProgramConfig,
) -> None:
    data = _data(config, ComputeResult(signals=(OVERSPEND_SIGNAL,)))
    assert data["signals"] == ()
    assert data["note"] is None
    assert data["empty_text"] == NO_SIGNAL_TEXT == "No blocked critical-path Dependency this week."


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            ComputeFailure(
                key="raid",
                status="skipped",
                reason="missing datasets: dependencies",
                missing_datasets=("dependencies",),
            ),
            "Not computed: missing datasets: dependencies",
        ),
        (
            ComputeFailure(key="raid", status="failed", reason="bad data"),
            "Not computed: bad data",
        ),
        (
            ComputeFailure(key="raid", status="signals_failed", reason="bad data"),
            "Signal check not run: bad data",
        ),
    ],
)
def test_a_skipped_or_failed_step_shows_a_note(
    config: ProgramConfig, failure: ComputeFailure, expected: str
) -> None:
    data = _data(config, ComputeResult(failures=(failure,)))
    assert data["note"] == expected
    assert data["signals"] == ()
    html = _html(config, ComputeResult(failures=(failure,)))
    assert expected in html
    assert NO_SIGNAL_TEXT not in html


def test_the_page_shows_the_signal_and_its_evidence(config: ProgramConfig) -> None:
    html = _html(config, ComputeResult(signals=(RAID_SIGNAL,)))
    assert "SIG-005-001" in html
    assert "Critical" in html
    assert "DEP-01" in html
    assert "INT-819" in html
    assert "MS-05" in html
    assert "2 independent Citations (Work Item, fact)" in html
    assert "2 corroborate, 0 contradict" in html
    assert NO_SIGNAL_TEXT not in html


def test_the_page_says_when_there_is_no_signal(config: ProgramConfig) -> None:
    html = _html(config, ComputeResult())
    assert NO_SIGNAL_TEXT in html
