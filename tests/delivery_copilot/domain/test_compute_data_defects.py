"""Compute step ``data_defects``: one category 7 Signal per data defect (FR-11, G-8)."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from datetime import date
from pathlib import Path

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import SignalProposal, WorkItemCitation
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.compute import ComputeFailure, ComputeInputs, run_compute
from delivery_copilot.domain.compute_data_defects import COMPUTE, DEFECT_LEVEL
from delivery_copilot.domain.runs import WeekSnapshot

WorkItemFactory = Callable[..., WorkItem]
PROGRAM = Program(program_id="PRG-ERP", name="Test Program", start_date=date(2026, 3, 2), weeks=10)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(
    config: ProgramConfig, work_items: tuple[WorkItem, ...] | None, week: int = 4
) -> ComputeInputs:
    datasets: dict[str, ValidationResult[ContractModel]] = {
        "program": ValidationResult(valid=(PROGRAM,), quarantined=()),
    }
    if work_items is not None:
        datasets["work_items"] = ValidationResult(valid=work_items, quarantined=())
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=week, datasets=datasets, gaps=())
    return ComputeInputs(snapshot=snapshot, config=config)


def test_the_step_is_signal_only_at_order_600() -> None:
    assert (COMPUTE.key, COMPUTE.order) == ("data_defects", 600)
    assert COMPUTE.datasets == ("program", "work_items")
    assert DEFECT_LEVEL is RiskLevel.LOW


def test_each_defect_is_one_low_category_7_signal_anchored_to_its_work_items(
    work_item: WorkItemFactory,
    config: ProgramConfig,
) -> None:
    items = (
        work_item("A-2", title="Same", acceptance_criteria=["Same"]),
        work_item("A-1", title="Same", acceptance_criteria=["Same"]),
        work_item("A-3", estimate_hours=None),
    )
    result = run_compute(_inputs(config, items), (COMPUTE,))
    assert result.failures == ()
    proposals = [
        SignalProposal.model_validate(s.model_dump(exclude={"signal_id"})) for s in result.signals
    ]
    assert proposals == [
        SignalProposal(
            category=SignalCategory.DATA_QUALITY,
            anchors=SignalAnchors(work_item_ids=("A-1", "A-2")),
            citations=(WorkItemCitation(work_item_id="A-1"), WorkItemCitation(work_item_id="A-2")),
            week=4,
            level=RiskLevel.LOW,
            description="Duplicate: Work Items A-1, A-2",
        ),
        SignalProposal(
            category=SignalCategory.DATA_QUALITY,
            anchors=SignalAnchors(work_item_ids=("A-3",)),
            citations=(WorkItemCitation(work_item_id="A-3"),),
            week=4,
            level=RiskLevel.LOW,
            description="Missing Estimate: Work Item A-3",
        ),
    ]
    assert [s.signal_id for s in result.signals] == ["SIG-004-001", "SIG-004-002"]


def test_the_description_holds_no_title_or_person(
    work_item: WorkItemFactory, config: ProgramConfig
) -> None:
    item = work_item("A-1", estimate_hours=None, title="Secret title", owner_id="P-777")
    [signal] = run_compute(_inputs(config, (item,)), (COMPUTE,)).signals
    assert "Secret" not in signal.description
    assert "P-777" not in signal.description


def test_clean_work_items_raise_no_signal(
    work_item: WorkItemFactory, config: ProgramConfig
) -> None:
    result = run_compute(_inputs(config, (work_item("A-1"),)), (COMPUTE,))
    assert result.signals == ()
    assert result.failures == ()


def test_the_step_is_skipped_without_work_items(config: ProgramConfig) -> None:
    result = run_compute(_inputs(config, None), (COMPUTE,))
    assert result.failures == (
        ComputeFailure(
            key="data_defects",
            status="skipped",
            reason="missing datasets: work_items",
            missing_datasets=("work_items",),
        ),
    )
