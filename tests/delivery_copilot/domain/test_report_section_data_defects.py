"""Run Report section Data defects: every category 7 Signal of the run (FR-2, FR-11)."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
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
from delivery_copilot.domain.compute import (
    ComputeFailure,
    ComputeInputs,
    ComputeResult,
    run_compute,
)
from delivery_copilot.domain.compute_data_defects import COMPUTE
from delivery_copilot.domain.report_section_data_defects import (
    NO_DEFECTS_TEXT,
    SECTION,
    DefectSignalRow,
)
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

WorkItemFactory = Callable[..., WorkItem]
NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
PROGRAM = Program(program_id="PRG-ERP", name="Test Program", start_date=date(2026, 3, 2), weeks=10)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(
    config: ProgramConfig,
    work_items: tuple[WorkItem, ...] | None,
    computed: ComputeResult | None = None,
) -> ReportInputs:
    datasets: dict[str, ValidationResult[ContractModel]] = {
        "program": ValidationResult(valid=(PROGRAM,), quarantined=()),
    }
    if work_items is not None:
        datasets["work_items"] = ValidationResult(valid=work_items, quarantined=())
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=4, datasets=datasets, gaps=())
    if computed is None:
        computed = run_compute(ComputeInputs(snapshot=snapshot, config=config), (COMPUTE,))
    record = RunRecord.from_snapshot(
        run_id="04-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )


# Any: section data is a mapping of plain values the partial reads by name.
def _data(inputs: ReportInputs) -> dict[str, Any]:
    return dict(SECTION.build(inputs))


def test_the_section_is_data_defects_at_order_600() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == ("data_defects", "Data defects", 600)
    assert SECTION.datasets == ("program", "work_items")


def test_each_defect_signal_is_a_row_with_its_work_items(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    items = (
        work_item("A-1", title="Same", acceptance_criteria=["Same"]),
        work_item("A-2", title="Same", acceptance_criteria=["Same"], estimate_hours=None),
    )
    data = _data(_inputs(config, items))
    assert data["message"] is None
    assert data["signals"] == (
        DefectSignalRow(
            signal_id="SIG-004-001",
            level="Low",
            description="Duplicate: Work Items A-1, A-2",
            work_item_ids=("A-1", "A-2"),
        ),
        DefectSignalRow(
            signal_id="SIG-004-002",
            level="Low",
            description="Missing Estimate: Work Item A-2",
            work_item_ids=("A-2",),
        ),
    )


def test_no_defect_says_so(config: ProgramConfig, work_item: WorkItemFactory) -> None:
    data = _data(_inputs(config, (work_item("A-1"),)))
    assert (data["message"], data["signals"]) == (None, ())
    assert data["empty_text"] == NO_DEFECTS_TEXT == "No data defect found by the code checks."


def test_other_categories_are_left_out_and_other_category_7_signals_shown(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    overspend = Signal(
        signal_id="SIG-004-001",
        category=SignalCategory.SYSTEMIC_OVERSPEND,
        anchors=SignalAnchors(workstream_ids=("WS-A",)),
        citations=(FactCitation(fact_id="burn_vs_plan.workstream.ws_a"),),
        week=4,
        level=RiskLevel.HIGH,
        description="Overspent",
    )
    drawdown = Signal(
        signal_id="SIG-004-002",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(workstream_ids=("WS-A",)),
        citations=(FactCitation(fact_id="contingency_unlinked.program"),),
        week=4,
        level=RiskLevel.LOW,
        description="Unlinked contingency drawdown: CD-1",
    )
    computed = ComputeResult(signals=(overspend, drawdown))
    data = _data(_inputs(config, (work_item("A-1"),), computed))
    assert data["signals"] == (
        DefectSignalRow(
            signal_id="SIG-004-002",
            level="Low",
            description="Unlinked contingency drawdown: CD-1",
            work_item_ids=(),
        ),
    )


def test_a_skipped_step_says_why(config: ProgramConfig) -> None:
    data = _data(_inputs(config, None))
    assert data["message"] == "Not computed: missing datasets: work_items"
    assert data["signals"] == ()


def test_a_failed_signal_check_says_why(config: ProgramConfig, work_item: WorkItemFactory) -> None:
    failure = ComputeFailure(key="data_defects", status="signals_failed", reason="bad data")
    computed = ComputeResult(failures=(failure,))
    data = _data(_inputs(config, (work_item("A-1"),), computed))
    assert data["message"] == "Not computed: bad data"


def test_missing_data_without_a_compute_result_says_why(config: ProgramConfig) -> None:
    data = _data(_inputs(config, None, ComputeResult.empty()))
    assert data["message"] == "Not computed: missing datasets: work_items"
