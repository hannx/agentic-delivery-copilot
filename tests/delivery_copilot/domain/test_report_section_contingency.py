"""Run Report section Contingency: each drawdown with its links, unlinked ones as a data gap."""

from __future__ import annotations

import copy
import json
import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.program_config import ProgramConfig, WorkstreamConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_contracts.source import DATASET_MODELS, OBJECT_DATASETS
from delivery_copilot.domain import compute_finance
from delivery_copilot.domain.compute import (
    ComputeFailure,
    ComputeInputs,
    ComputeResult,
    ComputeStep,
    run_compute,
)
from delivery_copilot.domain.compute_contingency import COMPUTE
from delivery_copilot.domain.report_section_contingency import (
    NOT_COMPUTED_TEXT,
    SECTION,
    SummaryRow,
)
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "mcp_delivery_data"
    / "fixtures"
    / "finance_week_hand_checked.json"
)
NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
RISK_DRAWDOWN = {
    "amount": "75.50",
    "dependency_id": None,
    "drawdown_id": "CD-003",
    "reason": "Risk R-1 materialised",
    "risk_id": "R-1",
    "week": 3,
    "work_item_id": None,
}
BOTH = (compute_finance.COMPUTE, COMPUTE)


def _raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    raw: dict[str, Any] = copy.deepcopy(data["snapshot"])
    raw["contingency_drawdowns"].append(copy.deepcopy(RISK_DRAWDOWN))
    return raw


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        base = ProgramConfig.model_validate(tomllib.load(file))
    return base.model_copy(
        update={
            "program_id": "PRG-HC",
            "workstreams": (
                WorkstreamConfig(workstream_id="WS-A", name="Alpha"),
                WorkstreamConfig(workstream_id="WS-B", name="Beta"),
            ),
        }
    )


def _snapshot(raw: dict[str, Any]) -> WeekSnapshot:
    datasets: dict[str, ValidationResult[ContractModel]] = {}
    for name, model in DATASET_MODELS.items():
        if name in raw:
            records = [raw[name]] if name in OBJECT_DATASETS else raw[name]
            datasets[name] = validate_records(model, records, source=name)
    return WeekSnapshot(program_id="PRG-HC", week=raw["week"], datasets=datasets, gaps=())


def _inputs(
    config: ProgramConfig,
    raw: dict[str, Any] | None = None,
    *,
    computed: ComputeResult | None = None,
    steps: tuple[ComputeStep, ...] = BOTH,
) -> ReportInputs:
    snapshot = _snapshot(_raw() if raw is None else raw)
    if computed is None:
        computed = run_compute(ComputeInputs(snapshot=snapshot, config=config), steps)
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )


# Any: section data is a mapping of plain values the partial reads by name.
def _data(inputs: ReportInputs) -> dict[str, Any]:
    return dict(SECTION.build(inputs))


def _summary(data: dict[str, Any], label: str) -> SummaryRow:
    row: SummaryRow = next(row for row in data["summary_rows"] if row.label == label)
    return row


def test_the_section_is_contingency_at_order_400() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == ("contingency", "Contingency", 400)
    assert SECTION.datasets == ("contract", "contingency_drawdowns", "contingency_reserve")


def test_summary_rows_show_reserve_used_remaining_linked_and_unlinked(
    config: ProgramConfig,
) -> None:
    data = _data(_inputs(config))
    assert data["message"] is None
    expected = {
        "Contingency reserve": "EUR 800.00",
        "Contingency used": "EUR 425.50",
        "Contingency remaining": "EUR 374.50",
        "Linked to a Work Item, Risk or Dependency": "EUR 275.50",
        "Not linked (data gap)": "EUR 150.00",
    }
    for label, text in expected.items():
        fact = _summary(data, label).fact
        assert fact is not None, label
        assert fact.text == text


def test_every_drawdown_is_listed_with_its_links_and_amount(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    rows = {row.drawdown_id: row for row in data["drawdown_rows"]}
    assert list(rows) == ["CD-001", "CD-002", "CD-003"]
    assert rows["CD-001"].links == (("Work Item", "A-1"),)
    assert rows["CD-002"].links == ()
    assert rows["CD-003"].links == (("Risk", "R-1"),)
    assert rows["CD-003"].amount.text == "EUR 75.50"
    assert rows["CD-003"].reason == "Risk R-1 materialised"
    assert rows["CD-003"].week == 3


def test_unlinked_drawdowns_are_the_data_gap(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    assert [row.drawdown_id for row in data["gap_rows"]] == ["CD-002"]


def test_all_linked_has_no_data_gap(config: ProgramConfig) -> None:
    raw = _raw()
    raw["contingency_drawdowns"] = [
        d for d in raw["contingency_drawdowns"] if d["drawdown_id"] != "CD-002"
    ]
    data = _data(_inputs(config, raw))
    assert data["gap_rows"] == ()
    assert data["signals"] == ()


def test_the_unlinked_drawdown_signal_is_listed_with_its_cited_facts(
    config: ProgramConfig,
) -> None:
    data = _data(_inputs(config))
    [signal] = data["signals"]
    assert signal.signal_id == "SIG-003-001"
    assert signal.level == "Medium"
    assert [fact.fact_id for fact in signal.facts] == [
        "contingency_drawdown.drawdown.cd_002",
        "contingency_unlinked.program",
    ]


def test_other_data_quality_signals_are_not_listed(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    other = Signal(
        signal_id="SIG-003-009",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=("A-1",)),
        citations=(WorkItemCitation(work_item_id="A-1"),),
        week=3,
        level=RiskLevel.LOW,
        description="Defect",
    )
    computed = ComputeResult(registry=inputs.computed.registry, signals=(other,))
    assert _data(_inputs(config, computed=computed))["signals"] == ()


def test_the_source_list_holds_only_this_steps_facts(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    listed = [fact.fact_id for fact in data["sources"]]
    assert len(listed) == len(set(listed))
    assert set(listed) == {
        "contingency_drawdown.drawdown.cd_001",
        "contingency_drawdown.drawdown.cd_002",
        "contingency_drawdown.drawdown.cd_003",
        "contingency_linked.program",
        "contingency_unlinked.program",
    }


def test_without_the_finance_step_finance_rows_are_not_computed(config: ProgramConfig) -> None:
    data = _data(_inputs(config, steps=(COMPUTE,)))
    assert data["message"] is None
    assert _summary(data, "Contingency reserve").fact is None
    assert _summary(data, "Contingency used").fact is None
    assert _summary(data, "Not linked (data gap)").fact is not None
    assert data["not_computed_text"] == NOT_COMPUTED_TEXT == "Not computed for this run"


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            ComputeFailure(
                key="contingency",
                status="skipped",
                reason="missing datasets: contingency_drawdowns",
                missing_datasets=("contingency_drawdowns",),
            ),
            "Not computed: missing datasets: contingency_drawdowns",
        ),
        (
            ComputeFailure(key="contingency", status="failed", reason="totals disagree"),
            "Not computed: totals disagree",
        ),
    ],
)
def test_a_skipped_or_failed_step_shows_no_figures(
    config: ProgramConfig, failure: ComputeFailure, expected: str
) -> None:
    data = _data(_inputs(config, computed=ComputeResult(failures=(failure,))))
    assert data["message"] == expected
    assert data["summary_rows"] == ()
    assert data["drawdown_rows"] == ()
    assert data["gap_rows"] == ()
    assert data["sources"] == ()


def test_without_any_compute_the_section_says_so(config: ProgramConfig) -> None:
    data = _data(_inputs(config, computed=ComputeResult.empty()))
    assert data["message"] == NOT_COMPUTED_TEXT


def test_a_failed_signal_check_keeps_the_figures_and_adds_a_note(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    failure = ComputeFailure(key="contingency", status="signals_failed", reason="bad check")
    computed = ComputeResult(registry=inputs.computed.registry, failures=(failure,))
    data = _data(_inputs(config, computed=computed))
    assert data["message"] is None
    assert data["note"] == "Signal check not run: bad check"
    assert len(data["drawdown_rows"]) == 3


def test_a_section_with_figures_has_no_note(config: ProgramConfig) -> None:
    assert _data(_inputs(config))["note"] is None


def test_rows_come_from_loaded_drawdowns_that_have_a_fact(config: ProgramConfig) -> None:
    computed = _inputs(config).computed
    raw = _raw()
    extra = copy.deepcopy(RISK_DRAWDOWN)
    extra["drawdown_id"] = "CD-009"
    raw["contingency_drawdowns"].append(extra)
    rows = _data(_inputs(config, raw, computed=computed))["drawdown_rows"]
    assert [row.drawdown_id for row in rows] == ["CD-001", "CD-002", "CD-003"]
    del raw["contingency_drawdowns"]
    assert _data(_inputs(config, raw, computed=computed))["drawdown_rows"] == ()
