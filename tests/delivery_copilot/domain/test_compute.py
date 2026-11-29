"""The compute runner: fact producers, then Signal checks, with code-assigned Signal IDs."""

from __future__ import annotations

import logging
import tomllib
from collections.abc import Iterable, Mapping
from datetime import date
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.facts import (
    Fact,
    FactRegistry,
    FactRegistryError,
    FactUnit,
    SourceReference,
)
from delivery_contracts.finance import Contract
from delivery_contracts.program import Program, Workstream
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import FactCitation, SignalProposal
from delivery_copilot.domain.compute import (
    ComputeFailure,
    ComputeInputs,
    ComputeResult,
    ComputeStep,
    FactProducer,
    SignalCheck,
    run_compute,
)
from delivery_copilot.domain.errors import ComputeStepError, FactComputationError
from delivery_copilot.domain.runs import WeekSnapshot

WEEK = 4
PROGRAM = {"program_id": "PRG-ERP", "name": "Test", "start_date": date(2026, 3, 2), "weeks": 10}
CONTRACT = {
    "contract_id": "CTR-001",
    "program_id": "PRG-ERP",
    "contract_value": "1000.00",
    "currency": "EUR",
    "planned_margin": "100.00",
    "signed_on": date(2026, 1, 19),
}
CONTRACT_SOURCE = SourceReference(dataset="contract", record_ids=("CTR-001",))


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _snapshot(**extra: list[object]) -> WeekSnapshot:
    datasets: dict[str, ValidationResult[ContractModel]] = {
        "program": validate_records(Program, [PROGRAM], source="program"),
        "contract": validate_records(Contract, [CONTRACT], source="contract"),
    }
    for name, records in extra.items():
        datasets[name] = validate_records(Workstream, records, source=name)
    return WeekSnapshot(program_id="PRG-ERP", week=WEEK, datasets=datasets, gaps=())


def _inputs(config: ProgramConfig, snapshot: WeekSnapshot | None = None) -> ComputeInputs:
    return ComputeInputs(snapshot=snapshot or _snapshot(), config=config)


def _fact(identifier: str, value: str = "10", **extra: object) -> Fact:
    fields: dict[str, object] = {
        "fact_id": identifier,
        "value": Decimal(value),
        "unit": FactUnit.MONEY,
        "currency": "EUR",
        "sources": (CONTRACT_SOURCE,),
    }
    fields.update(extra)
    return Fact.model_validate(fields)


def _proposal(*fact_ids: str, week: int = WEEK) -> SignalProposal:
    return SignalProposal(
        category=SignalCategory.SYSTEMIC_OVERSPEND,
        anchors=SignalAnchors(workstream_ids=("WS-INT",)),
        citations=tuple(FactCitation(fact_id=name) for name in fact_ids),
        week=week,
        level=RiskLevel.HIGH,
        description="Overspent",
    )


def _producing(*facts: Fact) -> FactProducer:
    def produce(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
        return facts

    return produce


def _checking(*proposals: SignalProposal) -> SignalCheck:
    def check(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
        return proposals

    return check


def _failing(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
    raise FactComputationError("no cost rate for role Tester")


def _step(
    key: str,
    order: int = 100,
    datasets: tuple[str, ...] = ("contract",),
    facts: FactProducer | None = None,
    signals: SignalCheck | None = None,
) -> ComputeStep:
    if signals is None:
        return ComputeStep(key=key, order=order, datasets=datasets, facts=facts or _producing())
    return ComputeStep(
        key=key, order=order, datasets=datasets, facts=facts or _producing(), signals=signals
    )


# --- inputs ---


def test_inputs_give_typed_records_and_the_week(config: ProgramConfig) -> None:
    inputs = _inputs(
        config,
        _snapshot(
            workstreams=[{"workstream_id": "WS-INT", "program_id": "PRG-ERP", "name": "Int"}]
        ),
    )
    assert inputs.week == WEEK
    assert inputs.record("contract", Contract).contract_id == "CTR-001"
    [workstream] = inputs.records("workstreams", Workstream)
    assert workstream.workstream_id == "WS-INT"


def test_inputs_name_the_datasets_that_did_not_load(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    assert inputs.missing(("contract", "rate_card", "milestones")) == ("rate_card", "milestones")


def test_an_object_dataset_with_no_valid_record_counts_as_missing(config: ProgramConfig) -> None:
    bad = dict(CONTRACT, contract_value="-1")
    datasets: Mapping[str, ValidationResult[ContractModel]] = {
        "contract": validate_records(Contract, [bad], source="contract")
    }
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=WEEK, datasets=datasets, gaps=())
    assert _inputs(config, snapshot).missing(("contract",)) == ("contract",)


def test_reading_a_dataset_that_did_not_load_fails_the_step(config: ProgramConfig) -> None:
    inputs = _inputs(config)
    with pytest.raises(FactComputationError, match="rate_card"):
        inputs.records("rate_card", Contract)
    with pytest.raises(FactComputationError, match="milestones"):
        inputs.record("milestones", Contract)


# --- steps ---


def test_a_step_refuses_a_bad_key_or_an_unknown_dataset() -> None:
    with pytest.raises(ComputeStepError, match="Finance"):
        _step("Finance")
    with pytest.raises(ComputeStepError, match="ledger"):
        _step("finance", datasets=("ledger",))


def test_steps_with_the_same_key_are_refused(config: ProgramConfig) -> None:
    with pytest.raises(ComputeStepError, match="finance"):
        run_compute(_inputs(config), (_step("finance"), _step("finance", order=300)))


# --- running ---


def test_facts_are_registered_in_step_order_and_later_steps_read_earlier_facts(
    config: ProgramConfig,
) -> None:
    seen: list[bool] = []

    def evm(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
        seen.append("budget.program" in registry)
        return (_fact("cpi.program", unit=FactUnit.RATIO, currency=None),)

    result = run_compute(
        _inputs(config),
        (
            _step("evm", order=300, facts=evm),
            _step("finance", order=200, facts=_producing(_fact("budget.program"))),
        ),
    )
    assert [fact.fact_id for fact in result.registry] == ["budget.program", "cpi.program"]
    assert seen == [True]
    assert result.failures == ()
    assert result.signals == ()


def test_signal_checks_run_after_every_fact_and_are_numbered_by_code(
    config: ProgramConfig,
) -> None:
    result = run_compute(
        _inputs(config),
        (
            _step("a", order=1, signals=_checking(_proposal("budget.program"))),
            _step(
                "b",
                order=2,
                facts=_producing(_fact("budget.program")),
                signals=_checking(_proposal("budget.program"), _proposal("budget.program")),
            ),
        ),
    )
    assert [signal.signal_id for signal in result.signals] == [
        "SIG-004-001",
        "SIG-004-002",
        "SIG-004-003",
    ]


def test_a_step_missing_datasets_is_skipped_and_named(
    config: ProgramConfig, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        result = run_compute(
            _inputs(config),
            (
                _step(
                    "finance",
                    datasets=("contract", "rate_card"),
                    facts=_producing(_fact("budget.program")),
                    signals=_checking(_proposal("budget.program")),
                ),
            ),
        )
    assert result.failures == (
        ComputeFailure(
            key="finance",
            status="skipped",
            reason="missing datasets: rate_card",
            missing_datasets=("rate_card",),
        ),
    )
    assert len(result.registry) == 0
    assert result.signals == ()
    assert "finance" in caplog.text


def test_a_failing_step_is_recorded_and_the_others_still_run(
    config: ProgramConfig, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        result = run_compute(
            _inputs(config),
            (
                _step("broken", facts=_failing),
                _step("finance", facts=_producing(_fact("budget.program"))),
            ),
        )
    assert result.failure_of("broken") == ComputeFailure(
        key="broken", status="failed", reason="no cost rate for role Tester"
    )
    assert result.failure_of("finance") is None
    assert "budget.program" in result.registry
    assert "no cost rate for role Tester" in caplog.text


def test_a_failing_signal_check_is_recorded(config: ProgramConfig) -> None:
    def check(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
        raise FactComputationError("threshold unusable")

    result = run_compute(
        _inputs(config),
        (_step("finance", facts=_producing(_fact("budget.program")), signals=check),),
    )
    assert result.failure_of("finance") == ComputeFailure(
        key="finance", status="signals_failed", reason="threshold unusable"
    )
    assert "budget.program" in result.registry


def test_a_duplicate_fact_stops_the_run(config: ProgramConfig) -> None:
    with pytest.raises(FactRegistryError, match="already registered"):
        run_compute(
            _inputs(config),
            (
                _step("a", facts=_producing(_fact("budget.program"))),
                _step("b", facts=_producing(_fact("budget.program"))),
            ),
        )


def test_an_unknown_namespace_or_wrong_audience_is_a_validation_error() -> None:
    with pytest.raises(ValidationError, match="unknown fact namespace"):
        _fact("ledger.program")
    with pytest.raises(ValidationError, match="namespace rule"):
        _fact("budget.program", audience="client_safe")


def test_a_signal_citing_an_unregistered_fact_stops_the_run(config: ProgramConfig) -> None:
    with pytest.raises(FactRegistryError, match=r"eac\.program"):
        run_compute(_inputs(config), (_step("a", signals=_checking(_proposal("eac.program"))),))


def test_a_signal_for_another_week_stops_the_run(config: ProgramConfig) -> None:
    with pytest.raises(ComputeStepError, match="week 3"):
        run_compute(
            _inputs(config),
            (
                _step(
                    "a",
                    facts=_producing(_fact("budget.program")),
                    signals=_checking(_proposal("budget.program", week=3)),
                ),
            ),
        )


def test_an_empty_result_holds_nothing() -> None:
    empty = ComputeResult.empty()
    assert len(empty.registry) == 0
    assert empty.signals == ()
    assert empty.failures == ()


def test_reading_an_object_dataset_without_a_valid_record_fails_the_step(
    config: ProgramConfig,
) -> None:
    bad = dict(CONTRACT, contract_value="-1")
    datasets: Mapping[str, ValidationResult[ContractModel]] = {
        "contract": validate_records(Contract, [bad], source="contract")
    }
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=WEEK, datasets=datasets, gaps=())
    with pytest.raises(FactComputationError, match="no valid record"):
        _inputs(config, snapshot).record("contract", Contract)


def test_a_signal_only_step_needs_no_fact_producer(config: ProgramConfig) -> None:
    signal_only = ComputeStep(
        key="raid", order=500, datasets=(), signals=_checking(_proposal("budget.program"))
    )
    result = run_compute(
        _inputs(config), (_step("finance", facts=_producing(_fact("budget.program"))), signal_only)
    )
    assert [signal.signal_id for signal in result.signals] == ["SIG-004-001"]
    assert result.failures == ()
