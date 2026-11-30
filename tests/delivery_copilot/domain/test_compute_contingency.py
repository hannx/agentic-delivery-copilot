"""The contingency compute step: one fact per drawdown, linked and unlinked totals (FR-15).

The week is the hand-checked finance week (reserve 800.00; CD-001 on Work Item A-1 200.00,
CD-002 unlinked 150.00), extended in some tests with CD-003 on a Risk (75.50) and CD-004 on
a Dependency (24.50). Expected values are worked out by hand.
"""

from __future__ import annotations

import copy
import json
import tomllib
from collections.abc import Iterable
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.facts import Fact, FactAudience, FactRegistry, FactUnit, SourceReference
from delivery_contracts.program_config import ProgramConfig, WorkstreamConfig
from delivery_contracts.signals import FactCitation
from delivery_contracts.source import DATASET_MODELS, OBJECT_DATASETS
from delivery_copilot.domain import compute_finance
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, ComputeStep, run_compute
from delivery_copilot.domain.compute_contingency import COMPUTE
from delivery_copilot.domain.runs import WeekSnapshot

FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "mcp_delivery_data"
    / "fixtures"
    / "finance_week_hand_checked.json"
)
RISK_DRAWDOWN = {
    "amount": "75.50",
    "dependency_id": None,
    "drawdown_id": "CD-003",
    "reason": "Risk R-1 materialised",
    "risk_id": "R-1",
    "week": 3,
    "work_item_id": None,
}
DEPENDENCY_DRAWDOWN = {
    "amount": "24.50",
    "dependency_id": "D-1",
    "drawdown_id": "CD-004",
    "reason": "Vendor slip",
    "risk_id": None,
    "week": 3,
    "work_item_id": None,
}


# Any: raw snapshot JSON, whose values vary by dataset.
def _raw(*extra: dict[str, Any]) -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    raw: dict[str, Any] = copy.deepcopy(data["snapshot"])
    raw["contingency_drawdowns"].extend(copy.deepcopy(list(extra)))
    return raw


def _mixed() -> dict[str, Any]:
    return _raw(RISK_DRAWDOWN, DEPENDENCY_DRAWDOWN)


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


def _run(
    config: ProgramConfig,
    raw: dict[str, Any],
    steps: tuple[ComputeStep, ...] = (compute_finance.COMPUTE, COMPUTE),
) -> ComputeResult:
    datasets: dict[str, ValidationResult[ContractModel]] = {}
    for name, model in DATASET_MODELS.items():
        if name in raw:
            records = [raw[name]] if name in OBJECT_DATASETS else raw[name]
            datasets[name] = validate_records(model, records, source=name)
    snapshot = WeekSnapshot(program_id="PRG-HC", week=raw["week"], datasets=datasets, gaps=())
    return run_compute(ComputeInputs(snapshot=snapshot, config=config), steps)


def test_the_step_is_contingency_at_order_400_reading_contract_and_drawdowns() -> None:
    assert (COMPUTE.key, COMPUTE.order) == ("contingency", 400)
    assert COMPUTE.datasets == ("contract", "contingency_drawdowns")


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("contingency_drawdown.drawdown.cd_001", "200.00"),
        ("contingency_drawdown.drawdown.cd_002", "150.00"),
        ("contingency_drawdown.drawdown.cd_003", "75.50"),
        ("contingency_drawdown.drawdown.cd_004", "24.50"),
        ("contingency_linked.program", "300.00"),
        ("contingency_unlinked.program", "150.00"),
        ("contingency_used.program", "450.00"),
    ],
)
def test_mixed_links_give_the_hand_checked_facts(
    config: ProgramConfig, identifier: str, expected: str
) -> None:
    result = _run(config, _mixed())
    assert result.failures == ()
    assert result.registry.get(identifier).value == Decimal(expected)


def test_each_drawdown_fact_cites_its_record_and_is_internal_money(config: ProgramConfig) -> None:
    fact = _run(config, _mixed()).registry.get("contingency_drawdown.drawdown.cd_003")
    assert fact.sources == (
        SourceReference(dataset="contingency_drawdowns", record_ids=("CD-003",)),
    )
    assert (fact.unit, fact.currency, fact.audience) == (
        FactUnit.MONEY,
        "EUR",
        FactAudience.INTERNAL,
    )


def test_totals_are_derived_from_their_drawdown_facts(config: ProgramConfig) -> None:
    registry = _run(config, _mixed()).registry
    assert registry.get("contingency_linked.program").derived_from == (
        "contingency_drawdown.drawdown.cd_001",
        "contingency_drawdown.drawdown.cd_003",
        "contingency_drawdown.drawdown.cd_004",
    )
    assert registry.get("contingency_unlinked.program").derived_from == (
        "contingency_drawdown.drawdown.cd_002",
    )


def test_one_category_7_signal_per_unlinked_drawdown(config: ProgramConfig) -> None:
    [signal] = _run(config, _mixed()).signals
    assert signal.category is SignalCategory.DATA_QUALITY
    assert signal.level is RiskLevel.MEDIUM
    assert signal.week == 3
    assert signal.anchors == SignalAnchors(drawdown_ids=("CD-002",))
    assert signal.citations == (
        FactCitation(fact_id="contingency_drawdown.drawdown.cd_002"),
        FactCitation(fact_id="contingency_unlinked.program"),
    )
    assert "CD-002" in signal.description
    assert "Extra effort" not in signal.description  # source text never enters a Signal


def test_no_drawdowns_give_zero_totals_from_the_dataset_and_no_signal(
    config: ProgramConfig,
) -> None:
    raw = _raw()
    raw["contingency_drawdowns"] = []
    result = _run(config, raw)
    assert result.failures == ()
    assert result.signals == ()
    for identifier in ("contingency_linked.program", "contingency_unlinked.program"):
        fact = result.registry.get(identifier)
        assert fact.value == Decimal(0)
        assert fact.sources == (SourceReference(dataset="contingency_drawdowns"),)
        assert fact.derived_from == ()


def test_all_linked_gives_zero_unlinked_and_no_signal(config: ProgramConfig) -> None:
    raw = _raw(RISK_DRAWDOWN)
    raw["contingency_drawdowns"] = [
        d for d in raw["contingency_drawdowns"] if d["drawdown_id"] != "CD-002"
    ]
    result = _run(config, raw)
    assert result.registry.get("contingency_unlinked.program").value == Decimal(0)
    assert result.registry.get("contingency_linked.program").value == Decimal("275.50")
    assert result.signals == ()


def _wrong_used(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
    source = SourceReference(dataset="contingency_drawdowns")
    return (
        Fact.model_validate(
            {
                "fact_id": "contingency_used.program",
                "value": Decimal("999.99"),
                "unit": FactUnit.MONEY,
                "currency": "EUR",
                "sources": (source,),
            }
        ),
    )


def test_totals_that_disagree_with_contingency_used_fail_the_step(config: ProgramConfig) -> None:
    stub = ComputeStep(key="finance", order=200, datasets=(), facts=_wrong_used)
    result = _run(config, _mixed(), (stub, COMPUTE))
    failure = result.failure_of("contingency")
    assert failure is not None
    assert failure.status == "failed"
    assert "contingency_used.program" in failure.reason
    assert not any(fact.fact_id.startswith("contingency_drawdown") for fact in result.registry)
    assert "contingency_unlinked.program" not in result.registry
    assert result.signals == ()


def test_without_the_finance_step_its_own_facts_are_still_registered(
    config: ProgramConfig,
) -> None:
    result = _run(config, _mixed(), (COMPUTE,))
    assert result.failures == ()
    assert "contingency_used.program" not in result.registry
    assert result.registry.get("contingency_unlinked.program").value == Decimal("150.00")
    assert len(result.signals) == 1


def test_a_duplicate_drawdown_id_fails_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    raw["contingency_drawdowns"].append(copy.deepcopy(raw["contingency_drawdowns"][0]))
    failure = _run(config, raw, (COMPUTE,)).failure_of("contingency")
    assert failure is not None
    assert failure.status == "failed"
    assert "contingency_drawdown.drawdown.cd_001" in failure.reason


def test_a_drawdown_id_that_gives_no_fact_id_fails_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    raw["contingency_drawdowns"][0]["drawdown_id"] = "--"
    failure = _run(config, raw, (COMPUTE,)).failure_of("contingency")
    assert failure is not None
    assert "--" in failure.reason


@pytest.mark.parametrize("dataset", ["contingency_drawdowns", "contract"])
def test_a_missing_dataset_skips_the_step(config: ProgramConfig, dataset: str) -> None:
    raw = _raw()
    del raw[dataset]
    failure = _run(config, raw, (COMPUTE,)).failure_of("contingency")
    assert failure is not None
    assert failure.status == "skipped"
    assert failure.missing_datasets == (dataset,)


def test_two_drawdown_ids_with_the_same_slug_fail_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    twin = copy.deepcopy(raw["contingency_drawdowns"][0])
    twin["drawdown_id"] = "cd_001"
    raw["contingency_drawdowns"].append(twin)
    failure = _run(config, raw, (COMPUTE,)).failure_of("contingency")
    assert failure is not None
    assert failure.status == "failed"
    assert "already" in failure.reason
