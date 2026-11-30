"""Run Report section EVM: the EVM and Earned Schedule facts per scope, rule and Signals."""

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
from delivery_contracts.program_config import EarnedValue, ProgramConfig, WorkstreamConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_contracts.source import DATASET_MODELS, OBJECT_DATASETS
from delivery_copilot.domain import compute_evm, compute_finance
from delivery_copilot.domain.compute import (
    ComputeFailure,
    ComputeInputs,
    ComputeResult,
    run_compute,
)
from delivery_copilot.domain.report_section_evm import (
    METRICS,
    NOT_COMPUTED_TEXT,
    NOT_DEFINED_TEXT,
    PHASE_2_NOTE,
    SECTION,
    MetricRow,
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


def _raw() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    return copy.deepcopy(data["snapshot"])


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


def _inputs(config: ProgramConfig, computed: ComputeResult | None = None) -> ReportInputs:
    snapshot = _snapshot(_raw())
    if computed is None:
        computed = run_compute(
            ComputeInputs(snapshot=snapshot, config=config),
            (compute_finance.COMPUTE, compute_evm.COMPUTE),
        )
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )


# Any: section data is a mapping of plain values the partial reads by name.
def _data(inputs: ReportInputs) -> dict[str, Any]:
    return dict(SECTION.build(inputs))


def _row(data: dict[str, Any], namespace: str) -> MetricRow:
    row: MetricRow = next(row for row in data["rows"] if row.namespace == namespace)
    return row


def test_the_section_is_evm_at_order_300_reading_the_compute_datasets() -> None:
    assert (SECTION.key, SECTION.order) == ("evm", 300)
    assert SECTION.title == "EVM and Earned Schedule"
    assert SECTION.datasets == compute_finance.DATASETS


def test_the_metrics_are_the_story_set_without_phase_2_figures() -> None:
    namespaces = [namespace for _, namespace in METRICS]
    for required in (
        "planned_value",
        "earned_value",
        "actual_cost",
        "cost_variance",
        "schedule_variance",
        "cpi",
        "spi",
        "eac",
        "etc",
        "schedule_variance_time",
        "spi_time",
    ):
        assert required in namespaces
    labels = " ".join(label for label, _ in METRICS)
    for absent in ("VAC", "TCPI", "extrapolation"):
        assert absent not in labels


def test_columns_are_the_program_then_each_workstream(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    assert data["message"] is None
    assert [column.label for column in data["columns"]] == [
        "Program PRG-HC",
        "WS-A Alpha",
        "WS-B Beta",
    ]


def test_rows_show_each_scope_resolved(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    cv = _row(data, "cost_variance")
    assert [fact.text if fact else None for fact in cv.facts] == [
        "EUR -4,760.00",
        "EUR -3,160.00",
        "EUR -1,600.00",
    ]
    svt = _row(data, "schedule_variance_time")
    assert [fact.text if fact else None for fact in svt.facts] == [
        "-1.5455 weeks",
        "-1.5455 weeks",
        "-1.0000 weeks",
    ]
    cpi = _row(data, "cpi")
    assert cpi.facts[2] is None  # WS-B has no Earned Value yet
    assert data["not_defined_text"] == NOT_DEFINED_TEXT == "Not defined yet"


def test_the_crediting_rule_and_phase_2_note_are_shown(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    assert data["crediting_rule"] == "0/100"
    assert data["phase_2_note"] == PHASE_2_NOTE
    for absent in ("VAC", "TCPI"):
        assert absent not in PHASE_2_NOTE
    fifty = config.model_copy(update={"earned_value": EarnedValue(crediting_rule="50/50")})
    assert _data(_inputs(fifty))["crediting_rule"] == "50/50"


def test_the_source_list_holds_only_the_story_facts(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    listed = [fact.fact_id for fact in data["sources"]]
    assert "cost_variance.program" in listed
    assert "earned_schedule.workstream.ws_b" in listed
    assert len(listed) == len(set(listed))
    for identifier in listed:
        assert identifier.split(".", 1)[0] in compute_evm.NAMESPACES


def test_schedule_signals_are_listed_with_their_cited_facts(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    first, second = data["signals"]
    assert first.signal_id == "SIG-003-001"
    assert first.level == "High"
    assert [fact.fact_id for fact in first.facts] == [
        "schedule_variance_time.workstream.ws_a",
        "spi_time.workstream.ws_a",
        "earned_schedule.workstream.ws_a",
    ]
    assert second.signal_id == "SIG-003-002"


def test_only_schedule_signals_are_listed(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    other = Signal(
        signal_id="SIG-003-009",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(work_item_ids=("A-1",)),
        citations=(WorkItemCitation(work_item_id="A-1"),),
        week=3,
        level=RiskLevel.LOW,
        description="A RAID Signal",
    )
    computed = ComputeResult(registry=inputs.computed.registry, signals=(other,))
    assert _data(_inputs(config, computed=computed))["signals"] == ()


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            ComputeFailure(
                key="evm",
                status="skipped",
                reason="missing datasets: contract",
                missing_datasets=("contract",),
            ),
            "Not computed: missing datasets: contract",
        ),
        (
            ComputeFailure(key="evm", status="failed", reason="finance facts missing"),
            "Not computed: finance facts missing",
        ),
    ],
)
def test_a_skipped_or_failed_step_shows_no_figures(
    config: ProgramConfig, failure: ComputeFailure, expected: str
) -> None:
    data = _data(_inputs(config, computed=ComputeResult(failures=(failure,))))
    assert data["message"] == expected
    assert data["rows"] == ()
    assert data["sources"] == ()


def test_without_any_compute_the_section_says_so(config: ProgramConfig) -> None:
    data = _data(_inputs(config, computed=ComputeResult.empty()))
    assert data["message"] == NOT_COMPUTED_TEXT
    assert data["rows"] == ()


def test_a_failed_signal_check_keeps_the_figures_and_adds_a_note(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    failure = ComputeFailure(key="evm", status="signals_failed", reason="threshold unusable")
    computed = ComputeResult(registry=inputs.computed.registry, failures=(failure,))
    data = _data(_inputs(config, computed=computed))
    assert data["message"] is None
    assert data["note"] == "Signal check not run: threshold unusable"
    assert data["rows"]


def test_a_section_with_figures_has_no_note(config: ProgramConfig) -> None:
    assert _data(_inputs(config))["note"] is None
