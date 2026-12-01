"""The finance compute step on the hand-checked week: facts, audience, sources and overspend.

The hand-checked week (``tests/mcp_delivery_data/fixtures/finance_week_hand_checked.json``)
was worked out by hand from its records; its expected figures are the oracle here.
"""

from __future__ import annotations

import copy
import json
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.facts import FactAudience, FactUnit, SourceReference
from delivery_contracts.program_config import EarnedValue, ProgramConfig, WorkstreamConfig
from delivery_contracts.signals import FactCitation
from delivery_contracts.source import DATASET_MODELS, OBJECT_DATASETS
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from delivery_copilot.domain.compute_finance import COMPUTE
from delivery_copilot.domain.runs import WeekSnapshot

FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "mcp_delivery_data"
    / "fixtures"
    / "finance_week_hand_checked.json"
)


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


def _run(config: ProgramConfig, raw: dict[str, Any] | None = None) -> ComputeResult:
    raw = _raw() if raw is None else raw
    datasets: dict[str, ValidationResult[ContractModel]] = {}
    for name, model in DATASET_MODELS.items():
        if name in raw:
            records = [raw[name]] if name in OBJECT_DATASETS else raw[name]
            datasets[name] = validate_records(model, records, source=name)
    snapshot = WeekSnapshot(program_id="PRG-HC", week=raw["week"], datasets=datasets, gaps=())
    return run_compute(ComputeInputs(snapshot=snapshot, config=config), (COMPUTE,))


def _value(result: ComputeResult, identifier: str) -> Decimal:
    return result.registry.get(identifier).value


def test_the_step_is_finance_at_order_200_and_reads_its_datasets() -> None:
    assert COMPUTE.key == "finance"
    assert COMPUTE.order == 200
    assert {"contract", "rate_card", "planned_value", "work_items", "milestones"} <= set(
        COMPUTE.datasets
    )


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("contract_value.program", "12000.00"),
        ("approved_change_requests.program", "500.00"),
        ("budget.program", "9200.00"),
        ("planned_value.program", "6800.00"),
        ("earned_value.program", "2000.00"),
        ("actual_cost.program", "6760.00"),
        ("eac.program", "31096.00"),
        ("planned_margin.program", "2500.00"),
        ("forecast_margin.program", "-19046.00"),
        ("margin_vs_plan.program", "-21546.00"),
        ("contingency_reserve.program", "800.00"),
        ("contingency_used.program", "350.00"),
        ("contingency_remaining.program", "450.00"),
        ("penalty_exposure.program", "1000.00"),
        ("bonus_at_risk.program", "300.00"),
        ("penalty_exposure.milestone.ms_01", "1000.00"),
        ("penalty_exposure.milestone.ms_02", "0"),
        ("bonus_at_risk.milestone.ms_02", "0"),
        ("bonus_at_risk.milestone.ms_03", "300.00"),
        ("budget.workstream.ws_a", "6000.00"),
        ("planned_value.workstream.ws_a", "5200.00"),
        ("earned_value.workstream.ws_a", "2000.00"),
        ("actual_cost.workstream.ws_a", "5160.00"),
        ("eac.workstream.ws_a", "15480.00"),
        ("actual_cost.workstream.ws_b", "1600.00"),
        ("burn_vs_plan.workstream.ws_b", "1"),
    ],
)
def test_facts_match_the_hand_checked_week(
    config: ProgramConfig, identifier: str, expected: str
) -> None:
    assert _value(_run(config), identifier) == Decimal(expected)


def test_burn_vs_plan_is_kept_unrounded(config: ProgramConfig) -> None:
    assert _value(_run(config), "burn_vs_plan.workstream.ws_a") == Decimal(5160) / Decimal(5200)


def test_undefined_figures_are_not_registered(config: ProgramConfig) -> None:
    result = _run(config)
    assert "eac.workstream.ws_b" not in result.registry  # no Earned Value yet
    assert "penalty_exposure.milestone.ms_03" not in result.registry  # no penalty term
    assert "bonus_at_risk.milestone.ms_01" not in result.registry  # no bonus term


def test_without_earned_value_the_forecast_and_margin_vs_plan_are_not_registered(
    config: ProgramConfig,
) -> None:
    raw = _raw()
    for item in raw["work_items"]:
        item["status_history"] = item["status_history"][:1]
    result = _run(config, raw)
    for identifier in ("eac.program", "forecast_margin.program", "margin_vs_plan.program"):
        assert identifier not in result.registry
    assert _value(result, "planned_margin.program") == Decimal(2500)


def test_every_fact_has_its_namespace_audience_a_unit_and_provenance(
    config: ProgramConfig,
) -> None:
    result = _run(config)
    assert len(result.registry) > 0
    for fact in result.registry:
        assert fact.sources or fact.derived_from
    assert result.registry.get("margin_vs_plan.program").audience is FactAudience.INTERNAL
    assert result.registry.get("penalty_exposure.program").audience is FactAudience.CLIENT_SAFE
    assert result.registry.get("burn_vs_plan.workstream.ws_a").unit is FactUnit.PERCENT
    assert result.registry.currency == "EUR"


def test_workstream_facts_cite_records_narrowed_to_the_workstream(config: ProgramConfig) -> None:
    fact = _run(config).registry.get("actual_cost.workstream.ws_a")
    assert SourceReference(dataset="work_items", workstream_id="WS-A") in fact.sources
    assert SourceReference(dataset="rate_card") in fact.sources


def test_margin_vs_plan_is_derived_from_the_forecast_and_planned_margin(
    config: ProgramConfig,
) -> None:
    fact = _run(config).registry.get("margin_vs_plan.program")
    assert fact.derived_from == ("forecast_margin.program", "planned_margin.program")


def test_no_overspend_signal_when_burn_is_within_the_threshold(config: ProgramConfig) -> None:
    assert _run(config).signals == ()


def test_a_workstream_over_the_threshold_raises_a_category_3_signal(
    config: ProgramConfig,
) -> None:
    raw = _raw()
    b_1 = next(item for item in raw["work_items"] if item["work_item_id"] == "B-1")
    b_1["logged_hours"][0]["hours"] = "25"  # 25 h x 80 = 2000 against 1600 planned: 1.25
    [signal] = _run(config, raw).signals
    assert signal.signal_id == "SIG-003-001"
    assert signal.category is SignalCategory.SYSTEMIC_OVERSPEND
    assert signal.level is RiskLevel.HIGH
    assert signal.week == 3
    assert signal.anchors == SignalAnchors(workstream_ids=("WS-B",))
    assert signal.citations == (
        FactCitation(fact_id="burn_vs_plan.workstream.ws_b"),
        FactCitation(fact_id="actual_cost.workstream.ws_b"),
        FactCitation(fact_id="planned_value.workstream.ws_b"),
    )
    assert signal.description == "Workstream WS-B cost burn is more than 15% over plan to date"


def _with_hours(raw: dict[str, Any], work_item_id: str, hours: str) -> dict[str, Any]:
    """Replace all of a Work Item's logged hours with ``hours`` in the fixture's week 3."""
    item = next(item for item in raw["work_items"] if item["work_item_id"] == work_item_id)
    item["logged_hours"] = [{"hours": hours, "person_id": "P-001", "week": 3}]
    return raw


def test_overspend_also_anchors_the_workstreams_work_items_at_local_burn(
    config: ProgramConfig,
) -> None:
    raw = _with_hours(_raw(), "B-1", "60")  # 60 h of an Estimate of 40: 1.5 x
    [signal] = _run(config, raw).signals
    assert signal.anchors == SignalAnchors(work_item_ids=("B-1",), workstream_ids=("WS-B",))


def test_overspend_does_not_anchor_another_workstreams_local_burn(
    config: ProgramConfig,
) -> None:
    raw = _with_hours(_raw(), "B-1", "25")  # WS-B overspent, B-1 below 1.5 x its Estimate
    raw = _with_hours(raw, "A-3", "40")  # A-3 at 2.5 x its Estimate of 16, in WS-A
    by_workstream = {
        signal.anchors.workstream_ids: signal.anchors.work_item_ids
        for signal in _run(config, raw).signals
    }
    assert by_workstream[("WS-B",)] == ()


def test_the_local_burn_ratio_comes_from_the_config(config: ProgramConfig) -> None:
    raw = _with_hours(_raw(), "B-1", "60")
    strict = config.model_copy(
        update={
            "thresholds": config.thresholds.model_copy(update={"alert_burn_ratio": Decimal("3")})
        }
    )
    [signal] = _run(strict, raw).signals
    assert signal.anchors == SignalAnchors(workstream_ids=("WS-B",))


def test_the_threshold_comes_from_the_config(config: ProgramConfig) -> None:
    raw = _raw()
    b_1 = next(item for item in raw["work_items"] if item["work_item_id"] == "B-1")
    b_1["logged_hours"][0]["hours"] = "25"
    lenient = config.model_copy(
        update={"thresholds": config.thresholds.model_copy(update={"workstream_overspend": 1})}
    )
    assert _run(lenient, raw).signals == ()


def test_a_role_without_a_rate_fails_the_step_and_registers_nothing(
    config: ProgramConfig,
) -> None:
    raw = _raw()
    raw["work_items"][0]["owner_role"] = "Tester"
    result = _run(config, raw)
    failure = result.failure_of("finance")
    assert failure is not None
    assert failure.status == "failed"
    assert "Tester" in failure.reason
    assert len(result.registry) == 0


def test_a_configured_workstream_without_a_budget_fails_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    raw["workstream_budgets"] = raw["workstream_budgets"][:1]
    failure = _run(config, raw).failure_of("finance")
    assert failure is not None
    assert "WS-B" in failure.reason


def test_the_50_50_rule_changes_earned_value(config: ProgramConfig) -> None:
    fifty = config.model_copy(update={"earned_value": EarnedValue(crediting_rule="50/50")})
    result = _run(fifty)
    assert result.failures == ()
    # Done items earn their full plan, started ones half (worked out by hand).
    assert _value(result, "earned_value.workstream.ws_a") == Decimal(4000)
    assert _value(result, "earned_value.workstream.ws_b") == Decimal(1600)
    assert _value(result, "earned_value.program") == Decimal(5600)


def test_missing_finance_datasets_skip_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    del raw["contract"], raw["rate_card"]
    failure = _run(config, raw).failure_of("finance")
    assert failure is not None
    assert failure.status == "skipped"
    assert failure.missing_datasets == ("contract", "rate_card")


def test_a_workstream_without_planned_value_has_no_burn(config: ProgramConfig) -> None:
    raw = _raw()
    raw["planned_value"] = [
        e for e in raw["planned_value"] if not e["work_item_id"].startswith("B")
    ]
    result = _run(config, raw)
    assert "burn_vs_plan.workstream.ws_b" not in result.registry
    assert _value(result, "planned_value.workstream.ws_b") == Decimal(0)


def test_without_milestone_terms_the_exposure_totals_are_zero_from_the_milestones(
    config: ProgramConfig,
) -> None:
    raw = _raw()
    raw["milestones"] = []
    result = _run(config, raw)
    for identifier in ("penalty_exposure.program", "bonus_at_risk.program"):
        fact = result.registry.get(identifier)
        assert fact.value == Decimal(0)
        assert fact.sources == (SourceReference(dataset="milestones"),)


def _failure_reason(config: ProgramConfig, raw: dict[str, Any]) -> str:
    failure = _run(config, raw).failure_of("finance")
    assert failure is not None
    assert failure.status == "failed"
    return failure.reason


def test_two_milestones_with_one_id_fail_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    raw["milestones"].append(copy.deepcopy(raw["milestones"][0]))
    assert "penalty_exposure.milestone.ms_01" in _failure_reason(config, raw)


def test_two_ids_with_the_same_slug_fail_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    twin = copy.deepcopy(raw["milestones"][0])
    twin["milestone_id"] = "ms_01"
    raw["milestones"].append(twin)
    assert "already" in _failure_reason(config, raw)


def test_a_source_id_without_letters_or_digits_fails_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    raw["milestones"][0]["milestone_id"] = "--"
    assert "--" in _failure_reason(config, raw)


def test_a_workstream_with_two_budget_records_fails_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    raw["workstream_budgets"].append(copy.deepcopy(raw["workstream_budgets"][0]))
    assert "WS-A" in _failure_reason(config, raw)


@pytest.mark.parametrize(
    ("dataset", "identifier"),
    [
        ("contingency_drawdowns", "contingency_used.program"),
        ("change_requests", "approved_change_requests.program"),
    ],
)
def test_repeated_record_ids_are_cited_once(
    config: ProgramConfig, dataset: str, identifier: str
) -> None:
    raw = _raw()
    raw[dataset].append(copy.deepcopy(raw[dataset][0]))
    result = _run(config, raw)
    assert result.failures == ()
    [source] = result.registry.get(identifier).sources
    assert len(source.record_ids) == len(set(source.record_ids))
