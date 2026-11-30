"""Run Report section Finance: every figure through ``resolve_fact``, linked to its sources."""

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
from delivery_copilot.domain.compute import (
    ComputeFailure,
    ComputeInputs,
    ComputeResult,
    run_compute,
)
from delivery_copilot.domain.compute_finance import COMPUTE, DATASETS
from delivery_copilot.domain.facts import ResolvedFact
from delivery_copilot.domain.report_section_finance import (
    NO_TERM_TEXT,
    NOT_COMPUTED_TEXT,
    NOT_DEFINED_TEXT,
    SECTION,
    FigureRow,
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


def _inputs(
    config: ProgramConfig, raw: dict[str, Any] | None = None, computed: ComputeResult | None = None
) -> ReportInputs:
    snapshot = _snapshot(_raw() if raw is None else raw)
    if computed is None:
        computed = run_compute(ComputeInputs(snapshot=snapshot, config=config), (COMPUTE,))
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )


# Any: section data is a mapping of plain values the partial reads by name.
def _data(inputs: ReportInputs) -> dict[str, Any]:
    return dict(SECTION.build(inputs))


def _program_row(data: dict[str, Any], label: str) -> FigureRow:
    row: FigureRow = next(row for row in data["program_rows"] if row.label == label)
    return row


def test_the_section_is_finance_at_order_200_reading_the_compute_datasets() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == ("finance", "Finance", 200)
    assert SECTION.datasets == DATASETS


def test_program_figures_are_resolved_facts(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    assert data["message"] is None
    margin = _program_row(data, "Margin vs Plan").fact
    assert margin is not None
    assert margin.fact_id == "margin_vs_plan.program"
    assert margin.text == "EUR -21,546.00"
    forecast = _program_row(data, "Forecast at completion (EAC)").fact
    assert forecast is not None
    assert forecast.text == "EUR 31,096.00"
    assert _program_row(data, "Penalty exposure").fact is not None


def test_program_planned_earned_value_and_cost_are_shown_even_without_earned_value(
    config: ProgramConfig,
) -> None:
    raw = _raw()
    for item in raw["work_items"]:
        item["status_history"] = item["status_history"][:1]
    data = _data(_inputs(config, raw))
    listed = {fact.fact_id for fact in data["sources"]}
    assert {"planned_value.program", "earned_value.program", "actual_cost.program"} <= listed
    planned = _program_row(data, "Planned Value to date").fact
    assert planned is not None
    assert planned.text == "EUR 6,800.00"


def test_workstream_rows_show_burn_and_figures(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    alpha, beta = data["workstream_rows"]
    assert (alpha.workstream_id, alpha.name) == ("WS-A", "Alpha")
    assert alpha.burn_vs_plan is not None
    assert alpha.burn_vs_plan.text == "99.2%"
    assert alpha.eac is not None
    assert beta.eac is None  # no Earned Value yet


def test_milestone_rows_show_exposure(config: ProgramConfig) -> None:
    data = _data(_inputs(config))
    rows = {row.milestone_id: row for row in data["milestone_rows"]}
    assert rows["MS-01"].penalty is not None
    assert rows["MS-01"].penalty.text == "EUR 1,000.00"
    assert rows["MS-01"].bonus is None
    assert data["no_term_text"] == NO_TERM_TEXT == "No such term in the contract"
    assert rows["MS-03"].bonus is not None


def test_an_undefined_figure_shows_not_defined_yet(config: ProgramConfig) -> None:
    raw = _raw()
    for item in raw["work_items"]:
        item["status_history"] = item["status_history"][:1]
    data = _data(_inputs(config, raw))
    assert _program_row(data, "Margin vs Plan").fact is None
    assert data["not_defined_text"] == NOT_DEFINED_TEXT == "Not defined yet"


def test_the_source_list_holds_every_shown_fact_and_what_it_derives_from(
    config: ProgramConfig,
) -> None:
    data = _data(_inputs(config))
    listed = {fact.fact_id for fact in data["sources"]}
    assert all(isinstance(fact, ResolvedFact) for fact in data["sources"])
    assert {"margin_vs_plan.program", "forecast_margin.program", "planned_margin.program"} <= listed
    contingency = {f"contingency_{name}.program" for name in ("reserve", "used", "remaining")}
    assert contingency <= listed  # the Contingency section links to these entries
    for fact in data["sources"]:
        assert set(fact.derived_from) <= listed
    assert len(listed) == len(data["sources"])


def test_overspend_signals_are_listed_with_their_cited_facts(config: ProgramConfig) -> None:
    raw = _raw()
    b_1 = next(item for item in raw["work_items"] if item["work_item_id"] == "B-1")
    b_1["logged_hours"][0]["hours"] = "25"
    data = _data(_inputs(config, raw))
    [signal] = data["signals"]
    assert signal.signal_id == "SIG-003-001"
    assert signal.level == "High"
    assert [fact.fact_id for fact in signal.facts] == [
        "burn_vs_plan.workstream.ws_b",
        "actual_cost.workstream.ws_b",
        "planned_value.workstream.ws_b",
    ]


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            ComputeFailure(
                key="finance",
                status="skipped",
                reason="missing datasets: contract",
                missing_datasets=("contract",),
            ),
            "Not computed: missing datasets: contract",
        ),
        (
            ComputeFailure(key="finance", status="failed", reason="no rate"),
            "Not computed: no rate",
        ),
    ],
)
def test_a_skipped_or_failed_step_shows_no_figures(
    config: ProgramConfig, failure: ComputeFailure, expected: str
) -> None:
    data = _data(_inputs(config, computed=ComputeResult(failures=(failure,))))
    assert data["message"] == expected
    assert data["program_rows"] == ()
    assert data["workstream_rows"] == ()
    assert data["sources"] == ()


def test_without_any_compute_the_section_says_so(config: ProgramConfig) -> None:
    data = _data(_inputs(config, computed=ComputeResult.empty()))
    assert data["message"] == NOT_COMPUTED_TEXT
    assert data["program_rows"] == ()


def test_only_overspend_signals_are_listed(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    other = Signal(
        signal_id="SIG-003-001",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=("A-1",)),
        citations=(WorkItemCitation(work_item_id="A-1"),),
        week=3,
        level=RiskLevel.LOW,
        description="Defect",
    )
    computed = ComputeResult(registry=inputs.computed.registry, signals=(other,))
    assert _data(_inputs(config, computed=computed))["signals"] == ()


def test_a_failed_signal_check_keeps_the_figures_and_adds_a_note(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    failure = ComputeFailure(key="finance", status="signals_failed", reason="threshold unusable")
    computed = ComputeResult(registry=inputs.computed.registry, failures=(failure,))
    data = _data(_inputs(config, computed=computed))
    assert data["message"] is None
    assert data["note"] == "Signal check not run: threshold unusable"
    assert _program_row(data, "Margin vs Plan").fact is not None


def test_a_section_with_figures_has_no_note(config: ProgramConfig) -> None:
    assert _data(_inputs(config))["note"] is None
