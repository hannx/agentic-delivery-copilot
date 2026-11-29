"""The compute step of the Weekly Run: fact producers, then Signal checks (AD-5, G-8, NFR-4).

Each compute module (``compute_<key>.py``) exposes one :class:`ComputeStep`. Steps run by
``order`` then key. First every step's fact producer runs and its facts join the run's Fact
Registry, so a later step can read an earlier step's facts. Then every step's Signal check
runs against the full registry, and code numbers the proposals (``assign_signal_id``).

A step whose datasets did not load is skipped, and one that raises
:class:`FactComputationError` is recorded as failed: either way the run continues. A bad
fact (duplicate ID, unknown namespace, wrong audience) or a Signal citing an unregistered
fact is a programming error and stops the run.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from typing import Final, Literal

from delivery_contracts.base import ContractModel
from delivery_contracts.facts import Fact, FactRegistry, FactRegistryError
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import FactCitation, Signal, SignalProposal
from delivery_contracts.source import DATASET_MODELS, OBJECT_DATASETS
from delivery_copilot.domain.errors import ComputeStepError, FactComputationError
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.signals import assign_signal_id

logger = logging.getLogger(__name__)

COMPUTE_KEY_PATTERN: Final = r"^[a-z][a-z0-9_]*$"
"""A compute step key: lowercase code name, also the suffix of its ``compute_<key>`` module."""
_COMPUTE_KEY: Final = re.compile(COMPUTE_KEY_PATTERN)


@dataclass(frozen=True)
class ComputeInputs:
    """What a compute step reads: the loaded week and the Program config."""

    snapshot: WeekSnapshot
    config: ProgramConfig

    @property
    def week(self) -> int:
        """The Program week of the run."""
        return self.snapshot.week

    def missing(self, datasets: Iterable[str]) -> tuple[str, ...]:
        """Return the given datasets that did not load, in the given order.

        A dataset that holds one object (e.g. ``contract``) also counts as missing when its
        record was quarantined.
        """
        return tuple(name for name in datasets if not self._loaded(name))

    def _loaded(self, name: str) -> bool:
        result = self.snapshot.datasets.get(name)
        if result is None:
            return False
        return name not in OBJECT_DATASETS or bool(result.valid)

    def records[M: ContractModel](self, dataset: str, model: type[M]) -> tuple[M, ...]:
        """Return the valid records of ``dataset`` that are ``model`` instances.

        Raises:
            FactComputationError: If the dataset did not load.
        """
        result = self.snapshot.datasets.get(dataset)
        if result is None:
            msg = f"dataset {dataset} did not load"
            raise FactComputationError(msg)
        return tuple(record for record in result.valid if isinstance(record, model))

    def record[M: ContractModel](self, dataset: str, model: type[M]) -> M:
        """Return the one record of an object dataset such as ``contract``.

        Raises:
            FactComputationError: If the dataset did not load or holds no valid record.
        """
        found = self.records(dataset, model)
        if not found:
            msg = f"dataset {dataset} holds no valid record"
            raise FactComputationError(msg)
        return found[0]


FactProducer = Callable[[ComputeInputs, FactRegistry], Iterable[Fact]]
"""Returns a step's facts; reads the registry built so far by earlier steps."""

SignalCheck = Callable[[ComputeInputs, FactRegistry], Iterable[SignalProposal]]
"""Returns a step's Signal proposals; reads the complete registry of the run."""


def no_facts(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
    """The fact producer of a step that only checks for Signals."""
    return ()


def no_signals(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
    """The Signal check of a step that has none."""
    return ()


@dataclass(frozen=True)
class ComputeStep:
    """One compute step: its key, place, the datasets it needs, its facts and Signal check.

    Attributes:
        key: Code name; the module is ``compute_<key>``.
        order: When it runs; lower first (numbers follow the report section of its story).
        datasets: Source datasets it reads; if any did not load, the step is skipped.
        facts: Produces the step's facts.
        signals: Proposes the step's Signals from the registry's facts.
    """

    key: str
    order: int
    datasets: tuple[str, ...]
    facts: FactProducer = no_facts
    signals: SignalCheck = no_signals

    def __post_init__(self) -> None:
        """Refuse a bad key or an unknown dataset."""
        if not _COMPUTE_KEY.fullmatch(self.key):
            msg = f"compute step key {self.key!r} must match {COMPUTE_KEY_PATTERN}"
            raise ComputeStepError(msg)
        unknown = [name for name in self.datasets if name not in DATASET_MODELS]
        if unknown:
            msg = f"compute step {self.key} names unknown datasets: {', '.join(unknown)}"
            raise ComputeStepError(msg)


@dataclass(frozen=True)
class ComputeFailure:
    """A step that did not run in full, and why.

    ``skipped``: its datasets did not load; ``failed``: its fact producer failed, so it
    registered nothing; ``signals_failed``: its facts are registered but its Signal check failed.
    """

    key: str
    status: Literal["skipped", "failed", "signals_failed"]
    reason: str
    missing_datasets: tuple[str, ...] = ()


@dataclass(frozen=True)
class ComputeResult:
    """What the compute step of a run produced: facts, numbered Signals and failures."""

    registry: FactRegistry = field(default_factory=FactRegistry)
    signals: tuple[Signal, ...] = ()
    failures: tuple[ComputeFailure, ...] = ()

    @classmethod
    def empty(cls) -> ComputeResult:
        """A result with no facts, Signals or failures: nothing was computed."""
        return cls()

    def failure_of(self, key: str) -> ComputeFailure | None:
        """Return the failure of step ``key``, or None if it ran in full."""
        return next((failure for failure in self.failures if failure.key == key), None)


def _ordered(steps: Iterable[ComputeStep]) -> tuple[ComputeStep, ...]:
    ordered = tuple(sorted(steps, key=lambda step: (step.order, step.key)))
    keys = [step.key for step in ordered]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        msg = f"duplicate compute step keys: {', '.join(duplicates)}"
        raise ComputeStepError(msg)
    return ordered


def _failed(
    step: ComputeStep,
    error: FactComputationError,
    status: Literal["failed", "signals_failed"] = "failed",
) -> ComputeFailure:
    logger.warning(
        "Compute step %s %s: %s",
        step.key,
        status,
        error,
        extra={"compute_step": step.key, "status": status, "reason": str(error)},
    )
    return ComputeFailure(key=step.key, status=status, reason=str(error))


def _skipped(step: ComputeStep, missing: tuple[str, ...]) -> ComputeFailure:
    reason = f"missing datasets: {', '.join(missing)}"
    logger.warning(
        "Compute step %s skipped: %s",
        step.key,
        reason,
        extra={"compute_step": step.key, "missing_datasets": missing},
    )
    return ComputeFailure(key=step.key, status="skipped", reason=reason, missing_datasets=missing)


def _check_proposal(
    step: ComputeStep, proposal: SignalProposal, inputs: ComputeInputs, registry: FactRegistry
) -> None:
    if proposal.week != inputs.week:
        msg = (
            f"compute step {step.key} proposed a Signal for week {proposal.week} "
            f"in the run of week {inputs.week}"
        )
        raise ComputeStepError(msg)
    for citation in proposal.citations:
        if isinstance(citation, FactCitation) and citation.fact_id not in registry:
            msg = f"compute step {step.key} cites fact {citation.fact_id}, which is not registered"
            raise FactRegistryError(msg)


def run_compute(inputs: ComputeInputs, steps: Sequence[ComputeStep]) -> ComputeResult:
    """Run every compute step on the loaded week and return the facts, Signals and failures.

    Raises:
        ComputeStepError: If two steps share a key, or a step proposes a Signal for
            another week.
        FactRegistryError: If a fact cannot join the registry, or a Signal cites a fact
            that is not registered.
        pydantic.ValidationError: If a producer builds an invalid fact.
    """
    registry = FactRegistry()
    failures: list[ComputeFailure] = []
    ran: list[ComputeStep] = []
    for step in _ordered(steps):
        missing = inputs.missing(step.datasets)
        if missing:
            failures.append(_skipped(step, missing))
            continue
        try:
            facts = tuple(step.facts(inputs, registry))
        except FactComputationError as error:
            failures.append(_failed(step, error))
            continue
        for fact in facts:
            registry.add(fact)
        ran.append(step)
    proposals: list[SignalProposal] = []
    for step in ran:
        try:
            found = tuple(step.signals(inputs, registry))
        except FactComputationError as error:
            failures.append(_failed(step, error, "signals_failed"))
            continue
        for proposal in found:
            _check_proposal(step, proposal, inputs, registry)
        proposals.extend(found)
    signals = tuple(
        assign_signal_id(proposal, ordinal=ordinal)
        for ordinal, proposal in enumerate(proposals, start=1)
    )
    return ComputeResult(registry=registry, signals=signals, failures=tuple(failures))
