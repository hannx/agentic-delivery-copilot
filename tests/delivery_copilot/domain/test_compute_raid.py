"""The RAID compute step: a category 5 Signal per blocked critical-path Dependency (FR-12).

Expected levels are hand-checked: likelihood 4 (configured for a blocked Dependency) times
the impact from the data. A Milestone penalty plus bonus of 30,750 on a contract of 1,025,000
is 3%, at or above the 2.5% minimum for impact 5, so 4 x 5 = 20, Critical. A Milestone 14
days late reaches the 10-day minimum for impact 4, so 4 x 4 = 16, High.
"""

from __future__ import annotations

import copy
from decimal import Decimal
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES
from delivery_contracts.program_config import (
    ProgramConfig,
    RiskMatrix,
    SourceConfig,
    WorkstreamConfig,
)
from delivery_contracts.signals import FactCitation, WorkItemCitation
from delivery_contracts.source import DATASET_MODELS
from delivery_copilot.domain.compute import (
    ComputeInputs,
    ComputeResult,
    ComputeStep,
    no_facts,
    run_compute,
)
from delivery_copilot.domain.compute_raid import COMPUTE
from delivery_copilot.domain.runs import WeekSnapshot

WEEK = 5


def _config() -> ProgramConfig:
    return ProgramConfig(
        program_id="PRG-HC",
        workstreams=(WorkstreamConfig(workstream_id="WS-INT", name="Integrations"),),
        sources=(SourceConfig(module="mcp_delivery_data.server"),),
        model_roles=DEFAULT_MODEL_ROLES,
    )


def _work_item(work_item_id: str, *, critical: bool) -> dict[str, Any]:
    return {
        "work_item_id": work_item_id,
        "workstream_id": "WS-INT",
        "title": f"Load {work_item_id}",
        "type": "Task",
        "owner_role": "Consultant",
        "owner_id": "P-001",
        "estimate_hours": "20",
        "logged_hours": [],
        "status_history": [{"changed_at": "2026-03-02T08:00:00Z", "status": "To Do"}],
        "created_at": "2026-03-02T08:00:00Z",
        "baseline_start": "2026-03-02",
        "baseline_due": "2026-04-24",
        "current_start": "2026-03-02",
        "current_due": "2026-04-24",
        "acceptance_criteria": ["Loaded"],
        "requirement_links": [],
        "dependency_ids": ["DEP-01"],
        "on_critical_path": critical,
    }


def _raw() -> dict[str, Any]:
    return {
        "dependencies": [
            {
                "dependency_id": "DEP-01",
                "description": "Item Master extract from the client",
                "owner_role": "Client data lead",
                "provider_type": "Client",
                "needed_by": "2026-04-17",
                "status": "Blocked",
                "work_item_ids": ["INT-819"],
                "milestone_id": "MS-05",
            },
            {
                "dependency_id": "DEP-02",
                "description": "Tax API keys",
                "owner_role": "Client IT",
                "provider_type": "Client",
                "needed_by": "2026-04-17",
                "status": "Open",
                "work_item_ids": ["INT-820"],
                "milestone_id": None,
            },
        ],
        "work_items": [
            _work_item("INT-819", critical=True),
            _work_item("INT-820", critical=True),
        ],
        "milestones": [
            {
                "milestone_id": "MS-05",
                "name": "Mock Cutover",
                "baseline_date": "2026-05-08",
                "forecast_date": "2026-05-08",
                "penalty": "15375.00",
                "bonus": "15375.00",
            }
        ],
    }


def _contract_value(inputs: ComputeInputs, registry: FactRegistry) -> tuple[Fact, ...]:
    source = SourceReference(dataset="contract", record_ids=("CTR-001",))
    return (
        Fact.model_validate(
            {
                "fact_id": "contract_value.program",
                "value": Decimal("1025000.00"),
                "unit": FactUnit.MONEY,
                "currency": "EUR",
                "sources": (source,),
            }
        ),
    )


CONTRACT_STEP = ComputeStep(key="contract_stub", order=200, datasets=(), facts=_contract_value)


def _run(
    raw: dict[str, Any] | None = None,
    *,
    config: ProgramConfig | None = None,
    with_contract: bool = True,
) -> ComputeResult:
    raw = _raw() if raw is None else raw
    datasets: dict[str, ValidationResult[ContractModel]] = {
        name: validate_records(DATASET_MODELS[name], records, source=name)
        for name, records in raw.items()
    }
    snapshot = WeekSnapshot(program_id="PRG-HC", week=WEEK, datasets=datasets, gaps=())
    steps = (COMPUTE, CONTRACT_STEP) if with_contract else (COMPUTE,)
    inputs = ComputeInputs(snapshot=snapshot, config=config or _config())
    return run_compute(inputs, steps)


def test_the_step_is_raid_at_order_500_and_only_checks_for_signals() -> None:
    assert COMPUTE.key == "raid"
    assert COMPUTE.order == 500
    assert set(COMPUTE.datasets) == {"dependencies", "work_items", "milestones"}
    assert COMPUTE.facts is no_facts


def test_a_blocked_critical_path_dependency_raises_one_critical_signal() -> None:
    result = _run()
    assert result.failures == ()
    [signal] = result.signals
    assert signal.signal_id == "SIG-005-001"
    assert signal.category is SignalCategory.RISK_AND_STATUS
    assert signal.week == WEEK
    assert signal.anchors.dependency_ids == ("DEP-01",)
    assert signal.anchors.work_item_ids == ("INT-819",)
    assert signal.anchors.milestone_ids == ("MS-05",)
    assert signal.level is RiskLevel.CRITICAL
    assert signal.citations == (
        WorkItemCitation(work_item_id="INT-819"),
        FactCitation(fact_id="contract_value.program"),
    )
    assert signal.description == (
        "Dependency DEP-01 is Blocked on the critical path (Work Items INT-819) for Milestone "
        "MS-05: Risk Score 20 = likelihood 4 \N{MULTIPLICATION SIGN} impact 5, Critical. "
        "Impact anchor: milestone penalty and bonus at stake, 3.0% of contract value."
    )


def test_an_open_dependency_raises_nothing() -> None:
    raw = _raw()
    raw["dependencies"][0]["status"] = "Open"
    assert _run(raw).signals == ()


def test_a_blocked_dependency_off_the_critical_path_raises_nothing() -> None:
    raw = _raw()
    raw["work_items"][0]["on_critical_path"] = False
    assert _run(raw).signals == ()


def test_a_blocked_dependency_whose_work_items_are_not_loaded_raises_nothing() -> None:
    raw = _raw()
    raw["work_items"] = raw["work_items"][1:]
    assert _run(raw).signals == ()


def test_only_critical_path_work_items_are_cited_but_all_are_anchored() -> None:
    raw = _raw()
    raw["dependencies"][0]["work_item_ids"] = ["INT-819", "INT-821"]
    raw["work_items"].append(_work_item("INT-821", critical=False))
    [signal] = _run(raw).signals
    assert signal.anchors.work_item_ids == ("INT-819", "INT-821")
    assert WorkItemCitation(work_item_id="INT-821") not in signal.citations
    assert "(Work Items INT-819)" in signal.description


def test_without_contract_value_the_signal_uses_the_schedule_delay() -> None:
    raw = _raw()
    raw["milestones"][0]["forecast_date"] = "2026-05-22"
    [signal] = _run(raw, with_contract=False).signals
    assert signal.level is RiskLevel.HIGH
    assert signal.citations == (WorkItemCitation(work_item_id="INT-819"),)
    assert "Risk Score 16 = likelihood 4 \N{MULTIPLICATION SIGN} impact 4, High." in (
        signal.description
    )
    assert "Impact anchor: critical-path delay against a Milestone, 14 days." in (
        signal.description
    )


def test_a_later_milestone_still_takes_the_higher_money_impact() -> None:
    raw = _raw()
    raw["milestones"][0]["forecast_date"] = "2026-05-22"
    [signal] = _run(raw).signals
    assert signal.level is RiskLevel.CRITICAL
    assert FactCitation(fact_id="contract_value.program") in signal.citations


def test_without_a_milestone_the_configured_unquantified_impact_applies() -> None:
    raw = _raw()
    raw["dependencies"][0]["milestone_id"] = None
    [signal] = _run(raw).signals
    assert signal.anchors.milestone_ids == ()
    assert signal.level is RiskLevel.ELEVATED  # 4 x 3 = 12
    assert signal.description == (
        "Dependency DEP-01 is Blocked on the critical path (Work Items INT-819): "
        "Risk Score 12 = likelihood 4 \N{MULTIPLICATION SIGN} impact 3, Elevated. "
        "Impact anchor: none quantifiable from the data, configured impact 3."
    )


def test_a_milestone_that_is_not_loaded_is_still_anchored_but_not_quantified() -> None:
    raw = _raw()
    raw["milestones"] = []
    [signal] = _run(raw).signals
    assert signal.anchors.milestone_ids == ("MS-05",)
    assert signal.level is RiskLevel.ELEVATED


def test_an_on_time_milestone_without_penalty_or_bonus_uses_the_configured_impact() -> None:
    raw = _raw()
    raw["milestones"][0]["penalty"] = None
    raw["milestones"][0]["bonus"] = None
    [signal] = _run(raw).signals
    assert signal.level is RiskLevel.ELEVATED  # on time is not quantifiable: 4 x 3 = 12
    assert signal.citations == (WorkItemCitation(work_item_id="INT-819"),)
    assert "configured impact 3" in signal.description


def test_a_late_milestone_without_penalty_or_bonus_sets_the_schedule_impact() -> None:
    raw = _raw()
    raw["milestones"][0]["penalty"] = None
    raw["milestones"][0]["bonus"] = None
    raw["milestones"][0]["forecast_date"] = "2026-05-10"
    [signal] = _run(raw).signals
    assert signal.level is RiskLevel.MEDIUM  # 2 days late reaches the 1-day minimum: 4 x 2 = 8
    assert "critical-path delay against a Milestone, 2 days." in signal.description


def test_without_contract_value_the_description_says_the_money_was_not_quantified() -> None:
    [signal] = _run(with_contract=False).signals
    assert signal.level is RiskLevel.ELEVATED  # on time, money not quantifiable: 4 x 3 = 12
    assert signal.description.endswith(
        "configured impact 3. Milestone penalty and bonus not quantified: "
        "contract value not computed this run."
    )


def test_with_contract_value_the_description_has_no_money_gap_clause() -> None:
    [signal] = _run().signals
    assert "not quantified" not in signal.description


def test_a_share_exactly_on_a_half_step_is_shown_rounded_half_up() -> None:
    raw = _raw()
    raw["milestones"][0]["penalty"] = "2562.50"  # 0.25% of 1,025,000, the impact 2 minimum
    raw["milestones"][0]["bonus"] = None
    [signal] = _run(raw).signals
    assert signal.level is RiskLevel.MEDIUM  # 4 x 2 = 8
    assert "penalty and bonus at stake, 0.3% of contract value." in signal.description


def test_a_level_lifted_by_the_any_five_rule_says_so() -> None:
    matrix = RiskMatrix(blocked_dependency_likelihood=5, unquantified_impact=1)
    config = _config().model_copy(update={"risk_matrix": matrix})
    raw = _raw()
    raw["dependencies"][0]["milestone_id"] = None
    [signal] = _run(raw, config=config).signals
    assert signal.level is RiskLevel.HIGH
    assert (
        "Risk Score 5 = likelihood 5 \N{MULTIPLICATION SIGN} impact 1, "
        "High (lifted by the any-5 rule)."
    ) in signal.description


def test_a_level_not_lifted_has_no_any_five_note() -> None:
    assert "any-5" not in _run().signals[0].description


def test_likelihood_and_unquantified_impact_come_from_the_config() -> None:
    base = _config()
    matrix = RiskMatrix(blocked_dependency_likelihood=5, unquantified_impact=4)
    config = base.model_copy(update={"risk_matrix": matrix})
    raw = _raw()
    raw["dependencies"][0]["milestone_id"] = None
    [signal] = _run(raw, config=config).signals
    assert signal.level is RiskLevel.CRITICAL  # 5 x 4 = 20
    assert "likelihood 5 \N{MULTIPLICATION SIGN} impact 4" in signal.description


@pytest.mark.parametrize("dataset", ["dependencies", "work_items", "milestones"])
def test_a_missing_dataset_skips_the_step(dataset: str) -> None:
    raw = copy.deepcopy(_raw())
    del raw[dataset]
    result = _run(raw)
    assert result.signals == ()
    failure = result.failure_of("raid")
    assert failure is not None
    assert failure.status == "skipped"
    assert failure.missing_datasets == (dataset,)
