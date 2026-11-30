"""The EVM compute step on the hand-checked week: facts, rule, edge cases and schedule Signals.

The hand-checked week (``tests/mcp_delivery_data/fixtures/finance_week_hand_checked.json``)
was worked out by hand from its records; its ``expected.evm`` figures are the oracle here.
The 50/50 and late-at-completion values were worked out by hand from the same records.
"""

from __future__ import annotations

import copy
import json
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any, Final

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.facts import (
    Fact,
    FactAudience,
    FactRegistry,
    FactUnit,
    SourceReference,
    fact_id,
)
from delivery_contracts.program_config import EarnedValue, ProgramConfig, WorkstreamConfig
from delivery_contracts.signals import FactCitation, Signal, WorkItemCitation
from delivery_contracts.source import DATASET_MODELS, OBJECT_DATASETS
from delivery_copilot.domain import compute_finance
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from delivery_copilot.domain.compute_evm import COMPUTE, NAMESPACES, is_schedule_signal
from delivery_copilot.domain.errors import FactComputationError
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.runs import WeekSnapshot

FIXTURE = (
    Path(__file__).resolve().parents[2]
    / "mcp_delivery_data"
    / "fixtures"
    / "finance_week_hand_checked.json"
)
SCOPES = {"PRG-HC": ("program",), "WS-A": ("workstream", "WS-A"), "WS-B": ("workstream", "WS-B")}
EVM_FIGURES = (
    "cost_variance",
    "schedule_variance",
    "cpi",
    "spi",
    "etc",
    "earned_schedule",
    "schedule_variance_time",
    "spi_time",
)


def _fixture() -> dict[str, Any]:
    data: dict[str, Any] = json.loads(FIXTURE.read_text())
    return data


def _raw() -> dict[str, Any]:
    return copy.deepcopy(_fixture()["snapshot"])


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


def _inputs(config: ProgramConfig, raw: dict[str, Any]) -> ComputeInputs:
    datasets: dict[str, ValidationResult[ContractModel]] = {}
    for name, model in DATASET_MODELS.items():
        if name in raw:
            records = [raw[name]] if name in OBJECT_DATASETS else raw[name]
            datasets[name] = validate_records(model, records, source=name)
    snapshot = WeekSnapshot(program_id="PRG-HC", week=raw["week"], datasets=datasets, gaps=())
    return ComputeInputs(snapshot=snapshot, config=config)


def _run(config: ProgramConfig, raw: dict[str, Any] | None = None) -> ComputeResult:
    inputs = _inputs(config, _raw() if raw is None else raw)
    return run_compute(inputs, (compute_finance.COMPUTE, COMPUTE))


def _fifty(config: ProgramConfig) -> ProgramConfig:
    return config.model_copy(update={"earned_value": EarnedValue(crediting_rule="50/50")})


def _shown(result: ComputeResult, identifier: str) -> Decimal:
    return resolve_fact(result.registry, identifier).value


ON_TIME: Final = "2026-03-27T16:00:00Z"
"""Friday of Program week 4, the plan's last week (the Program starts Monday 2 March)."""
LATE: Final = "2026-04-08T16:00:00Z"
"""Wednesday of Program week 6, two weeks after the plan's last week."""


def _all_done(raw: dict[str, Any], at: str = ON_TIME) -> dict[str, Any]:
    for item in raw["work_items"]:
        if item["status_history"][-1]["status"] != "Done":
            item["status_history"].append({"changed_at": at, "status": "Done"})
    return raw


def test_the_step_is_evm_at_order_300_reading_the_finance_datasets() -> None:
    assert COMPUTE.key == "evm"
    assert COMPUTE.order == 300
    assert COMPUTE.datasets == compute_finance.DATASETS
    assert set(NAMESPACES) == set(EVM_FIGURES)


@pytest.mark.parametrize("scope_id", SCOPES)
@pytest.mark.parametrize("namespace", EVM_FIGURES)
def test_facts_match_the_hand_checked_week(
    config: ProgramConfig, scope_id: str, namespace: str
) -> None:
    [expected] = [e for e in _fixture()["expected"]["evm"] if e["scope_id"] == scope_id]
    identifier = fact_id(namespace, *SCOPES[scope_id])
    result = _run(config)
    assert result.failures == ()
    if expected[namespace] is None:
        assert identifier not in result.registry
    else:
        assert _shown(result, identifier) == Decimal(expected[namespace])


def test_figures_are_kept_unrounded(config: ProgramConfig) -> None:
    registry = _run(config).registry
    assert registry.get("cpi.program").value == Decimal(2000) / Decimal(6760)
    assert registry.get("earned_schedule.program").value == 1 + Decimal(1000) / Decimal(2200)


def test_units_audience_and_provenance(config: ProgramConfig) -> None:
    registry = _run(config).registry
    cv = registry.get("cost_variance.workstream.ws_a")
    assert (cv.unit, cv.currency, cv.audience) == (FactUnit.MONEY, "EUR", FactAudience.INTERNAL)
    assert cv.derived_from == (
        "earned_value.workstream.ws_a",
        "actual_cost.workstream.ws_a",
    )
    es = registry.get("earned_schedule.workstream.ws_a")
    assert (es.unit, es.audience) == (FactUnit.WEEKS, FactAudience.CLIENT_SAFE)
    assert es.derived_from == ("earned_value.workstream.ws_a",)
    assert es.sources == (
        SourceReference(dataset="planned_value", workstream_id="WS-A"),
        SourceReference(dataset="work_items", workstream_id="WS-A"),
    )
    assert registry.get("schedule_variance_time.program").unit is FactUnit.WEEKS
    assert registry.get("spi_time.program").unit is FactUnit.RATIO
    assert registry.get("schedule_variance_time.program").derived_from == (
        "earned_schedule.program",
    )
    assert registry.get("etc.program").derived_from == ("eac.program", "actual_cost.program")


def test_the_step_registers_only_its_own_namespaces(config: ProgramConfig) -> None:
    inputs = _inputs(config, _raw())
    registry = FactRegistry()
    for fact in compute_finance.COMPUTE.facts(inputs, registry):
        registry.add(fact)
    facts = tuple(COMPUTE.facts(inputs, registry))
    assert facts
    assert {fact.fact_id.split(".", 1)[0] for fact in facts} <= set(NAMESPACES)


@pytest.mark.parametrize(
    ("identifier", "expected"),
    [
        ("earned_value.workstream.ws_a", "4000.00"),
        ("earned_value.workstream.ws_b", "1600.00"),
        ("earned_value.program", "5600.00"),
        ("earned_schedule.workstream.ws_a", "2.4000"),
        ("earned_schedule.workstream.ws_b", "3.0000"),
        ("earned_schedule.program", "2.6667"),
    ],
)
def test_fifty_fifty_changes_earned_value_and_schedule(
    config: ProgramConfig, identifier: str, expected: str
) -> None:
    result = _run(_fifty(config))
    assert result.failures == ()
    assert _shown(result, identifier) == Decimal(expected)


def test_without_earned_value_cpi_and_etc_are_not_registered(config: ProgramConfig) -> None:
    raw = _raw()
    for item in raw["work_items"]:
        item["status_history"] = item["status_history"][:1]
    result = _run(config, raw)
    for identifier in ("cpi.program", "etc.program", "cpi.workstream.ws_a"):
        assert identifier not in result.registry
    for namespace in ("cost_variance", "schedule_variance", "spi", "earned_schedule"):
        assert fact_id(namespace, "program") in result.registry


def test_a_scope_without_a_plan_has_no_spi_or_earned_schedule(config: ProgramConfig) -> None:
    raw = _raw()
    raw["planned_value"] = [
        e for e in raw["planned_value"] if not e["work_item_id"].startswith("B")
    ]
    result = _run(config, raw)
    for namespace in ("spi", "earned_schedule", "schedule_variance_time", "spi_time"):
        assert fact_id(namespace, "workstream", "WS-B") not in result.registry
    assert fact_id("schedule_variance", "workstream", "WS-B") in result.registry
    assert fact_id("earned_schedule", "program") in result.registry


def test_earned_value_at_the_total_plan_gives_the_last_planned_week(
    config: ProgramConfig,
) -> None:
    result = _run(config, _all_done(_raw()))
    for scope in SCOPES.values():
        assert _shown(result, fact_id("earned_schedule", *scope)) == Decimal(4)


def test_late_at_completion_raises_schedule_signals_citing_earned_schedule_only(
    config: ProgramConfig,
) -> None:
    # The 4-week plan's last items became Done in week 6; the run is week 8. Every scope is
    # fully earned, so ES = 4 and Actual Time stops at the completion week, 6 (Lipke):
    # SV(t) = 4 - 6 = -2 (not 4 - 8 = -4); SPI(t) = 4 / 6 = 0.6667. Money SV = 0, SPI = 1.
    raw = _all_done(_raw(), at=LATE)
    raw["week"] = 8
    result = _run(config, raw)
    assert _shown(result, "schedule_variance.workstream.ws_a") == 0
    assert _shown(result, "spi.workstream.ws_a") == 1
    assert _shown(result, "schedule_variance_time.workstream.ws_a") == Decimal(-2)
    assert _shown(result, "spi_time.workstream.ws_a") == Decimal("0.6667")
    signals = [s for s in result.signals if s.category is SignalCategory.RISK_AND_STATUS]
    assert [s.anchors for s in signals] == [
        SignalAnchors(workstream_ids=("WS-A",)),
        SignalAnchors(workstream_ids=("WS-B",)),
    ]
    for signal, slug in zip(signals, ("ws_a", "ws_b"), strict=True):
        assert signal.level is RiskLevel.HIGH
        assert signal.week == 8
        assert signal.citations == (
            FactCitation(fact_id=f"schedule_variance_time.workstream.{slug}"),
            FactCitation(fact_id=f"spi_time.workstream.{slug}"),
            FactCitation(fact_id=f"earned_schedule.workstream.{slug}"),
        )
    assert "WS-A" in signals[0].description
    assert "behind schedule" in signals[0].description


@pytest.mark.parametrize("week", [6, 8])
def test_a_scope_finished_on_time_gets_no_worse_after_its_last_planned_week(
    config: ProgramConfig, week: int
) -> None:
    # Every item Done by week 4 (A-1 in week 2, B-2 in week 3, the rest in week 4), the plan's
    # last week. ES = 4 and Actual Time stops at completion week 4, so in any later run week
    # SV(t) = 4 - 4 = 0 and SPI(t) = 4 / 4 = 1: on time, no schedule Signal.
    raw = _all_done(_raw())
    raw["week"] = week
    result = _run(config, raw)
    for scope in SCOPES.values():
        assert _shown(result, fact_id("schedule_variance_time", *scope)) == 0
        assert _shown(result, fact_id("spi_time", *scope)) == 1
    assert [s for s in result.signals if is_schedule_signal(s)] == []


def test_a_frozen_actual_time_cites_the_work_items_it_came_from(config: ProgramConfig) -> None:
    raw = _all_done(_raw(), at=LATE)
    raw["week"] = 8
    fact = _run(config, raw).registry.get("schedule_variance_time.workstream.ws_a")
    assert SourceReference(dataset="work_items", workstream_id="WS-A") in fact.sources


def test_a_slip_at_the_threshold_raises_a_signal_and_less_does_not(
    config: ProgramConfig,
) -> None:
    # Week 3: WS-A SV(t) = -1.5455, WS-B SV(t) = -1 (at the 1-week threshold).
    signals = _run(config).signals
    assert [s.anchors.workstream_ids for s in signals] == [("WS-A",), ("WS-B",)]


def test_the_slip_threshold_comes_from_the_config(config: ProgramConfig) -> None:
    lenient = config.model_copy(
        update={"thresholds": config.thresholds.model_copy(update={"schedule_slip_weeks": 2})}
    )
    assert _run(lenient).signals == ()


def test_no_program_level_schedule_signal(config: ProgramConfig) -> None:
    for signal in _run(config).signals:
        assert signal.anchors.workstream_ids
        for citation in signal.citations:
            assert isinstance(citation, FactCitation)
            assert ".program" not in citation.fact_id


def test_failed_finance_facts_fail_the_step_with_a_readable_reason(
    config: ProgramConfig,
) -> None:
    raw = _raw()
    raw["work_items"][0]["owner_role"] = "Tester"
    failure = _run(config, raw).failure_of("evm")
    assert failure is not None
    assert failure.status == "failed"
    assert failure.reason == (
        "Planned Value, Earned Value and Actual Cost are not computed for the Program "
        "in this run, so its EVM and Earned Schedule figures cannot be computed."
    )


def test_skipped_finance_skips_the_step(config: ProgramConfig) -> None:
    raw = _raw()
    del raw["contract"]
    failure = _run(config, raw).failure_of("evm")
    assert failure is not None
    assert failure.status == "skipped"
    assert failure.missing_datasets == ("contract",)


def test_an_invalid_fact_fails_the_step_with_a_readable_reason(config: ProgramConfig) -> None:
    # Finance figures without a currency (not money) leave the run without one, so the
    # money EVM figures cannot be recorded.
    registry = FactRegistry()
    for namespace in ("planned_value", "earned_value", "actual_cost"):
        for scope in SCOPES.values():
            registry.add(
                Fact.model_validate(
                    {
                        "fact_id": fact_id(namespace, *scope),
                        "value": Decimal(1),
                        "unit": FactUnit.RATIO,
                        "sources": (SourceReference(dataset="work_items"),),
                    }
                )
            )
    with pytest.raises(FactComputationError, match="cannot record a cost_variance fact"):
        tuple(COMPUTE.facts(_inputs(config, _raw()), registry))


def test_near_completion_money_spi_looks_fine_while_time_shows_the_slip(
    config: ProgramConfig,
) -> None:
    # Week 6 of the 4-week plan, 50/50, every item Done except A-3 (In Progress).
    # Program: PV to date = all 9200; EV = 9200 - half of A-3's 1600 = 8400;
    #   SPI = 8400 / 9200 = 0.91304... -> 0.9130 (near 1, and below it).
    # WS-A: EV = 2000 + 2400 + 800 = 5200; cumulative PV 0, 1000, 3200, 5200, 6000;
    #   C(3) = 5200 <= EV < 6000, so ES = 3 + 0 / 800 = 3; SV(t) = 3 - 6 = -3 weeks.
    raw = _raw()
    for item in raw["work_items"]:
        if item["work_item_id"] != "A-3" and item["status_history"][-1]["status"] != "Done":
            item["status_history"].append({"changed_at": "2026-03-27T16:00:00Z", "status": "Done"})
    raw["week"] = 6
    result = _run(_fifty(config), raw)
    assert _shown(result, "spi.program") == Decimal("0.9130")
    assert _shown(result, "schedule_variance_time.workstream.ws_a") == Decimal(-3)
    [signal] = [s for s in result.signals if s.anchors.workstream_ids == ("WS-A",)]
    assert is_schedule_signal(signal)
    assert signal.citations == (
        FactCitation(fact_id="schedule_variance_time.workstream.ws_a"),
        FactCitation(fact_id="spi_time.workstream.ws_a"),
        FactCitation(fact_id="earned_schedule.workstream.ws_a"),
    )


def _signal(category: SignalCategory, citation: FactCitation | WorkItemCitation) -> Signal:
    return Signal(
        signal_id="SIG-003-001",
        category=category,
        anchors=SignalAnchors(workstream_ids=("WS-A",)),
        citations=(citation,),
        week=3,
        level=RiskLevel.HIGH,
        description="A Signal",
    )


@pytest.mark.parametrize(
    ("category", "citation", "expected"),
    [
        (
            SignalCategory.RISK_AND_STATUS,
            FactCitation(fact_id="schedule_variance_time.workstream.ws_a"),
            True,
        ),
        (SignalCategory.RISK_AND_STATUS, WorkItemCitation(work_item_id="A-1"), False),
        (
            SignalCategory.RISK_AND_STATUS,
            FactCitation(fact_id="spi.workstream.ws_a"),
            False,
        ),
        (
            SignalCategory.SYSTEMIC_OVERSPEND,
            FactCitation(fact_id="schedule_variance_time.workstream.ws_a"),
            False,
        ),
    ],
)
def test_is_schedule_signal(
    category: SignalCategory, citation: FactCitation | WorkItemCitation, expected: bool
) -> None:
    assert is_schedule_signal(_signal(category, citation)) is expected
