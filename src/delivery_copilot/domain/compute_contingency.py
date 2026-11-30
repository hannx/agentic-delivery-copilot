"""Compute step ``contingency``: each contingency drawdown and what consumed it (FR-15).

Registers one fact per drawdown (``contingency_drawdown.drawdown.<id>``) and the Program's
linked and unlinked totals. When the finance step registered contingency used, linked plus
unlinked must equal it, or the step fails: both are summed from the same drawdown records, so
the check guards the finance and contingency steps against disagreeing with each other, not
against bad source data. Its Signal check raises one category 7 (data
quality) Signal per drawdown that is linked to no Work Item, Risk or Dependency.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Final

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference, fact_id
from delivery_contracts.finance import ContingencyDrawdown, Contract
from delivery_contracts.signals import FactCitation, SignalProposal
from delivery_copilot.domain import contingency
from delivery_copilot.domain.compute import ComputeInputs, ComputeStep
from delivery_copilot.domain.errors import FactComputationError

KEY: Final = "contingency"
ORDER: Final = 400
DATASETS: Final = ("contract", "contingency_drawdowns")
"""Every dataset the step reads: the contract for its currency, and the drawdowns."""
PROGRAM_SCOPE: Final = ("program",)
DRAWDOWN_DATASET: Final = "contingency_drawdowns"
LINKED_ID: Final = fact_id("contingency_linked", *PROGRAM_SCOPE)
UNLINKED_ID: Final = fact_id("contingency_unlinked", *PROGRAM_SCOPE)
UNLINKED_DRAWDOWN_LEVEL: Final = RiskLevel.MEDIUM
"""The PRD sets no level for category 7 Signals; Medium is this story's choice."""
USED_ID: Final = fact_id("contingency_used", *PROGRAM_SCOPE)
"""Registered by the finance step (Story 2.4); read here, never registered again."""


def drawdown_scope(drawdown_id: str) -> tuple[str, ...]:
    """The fact ID scope of a drawdown: ``drawdown.<slug>``."""
    return ("drawdown", drawdown_id)


def drawdown_fact_id(drawdown_id: str) -> str:
    """The fact ID of a drawdown's amount.

    Raises:
        FactComputationError: If the drawdown ID gives no valid fact ID.
    """
    try:
        return fact_id("contingency_drawdown", *drawdown_scope(drawdown_id))
    except ValueError as error:
        msg = f"cannot record contingency drawdown {drawdown_id}: {error}"
        raise FactComputationError(msg) from error


def _money(
    identifier: str,
    value: Decimal,
    currency: str,
    *,
    sources: Iterable[SourceReference] = (),
    derived_from: Iterable[str] = (),
) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": value,
            "unit": FactUnit.MONEY,
            "currency": currency,
            "sources": tuple(sources),
            "derived_from": tuple(derived_from),
        }
    )


def _drawdown_facts(drawdowns: Iterable[ContingencyDrawdown], currency: str) -> dict[str, Fact]:
    """One fact per drawdown, keyed by drawdown ID; IDs that give one fact ID fail the step."""
    facts: dict[str, Fact] = {}
    for drawdown in drawdowns:
        identifier = drawdown_fact_id(drawdown.drawdown_id)
        if any(fact.fact_id == identifier for fact in facts.values()):
            msg = f"fact {identifier} is already computed: two drawdowns share its ID"
            raise FactComputationError(msg)
        source = SourceReference(dataset=DRAWDOWN_DATASET, record_ids=(drawdown.drawdown_id,))
        facts[drawdown.drawdown_id] = _money(
            identifier, drawdown.amount, currency, sources=(source,)
        )
    return facts


def _total(
    identifier: str,
    part: tuple[ContingencyDrawdown, ...],
    total: Decimal,
    by_id: dict[str, Fact],
    currency: str,
) -> Fact:
    """A total derived from its drawdown facts, or from the dataset when there are none."""
    derived = tuple(by_id[drawdown.drawdown_id].fact_id for drawdown in part)
    if derived:
        return _money(identifier, total, currency, derived_from=derived)
    source = SourceReference(dataset=DRAWDOWN_DATASET)
    return _money(identifier, total, currency, sources=(source,))


def _facts(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
    """Return the drawdown facts and the linked and unlinked totals.

    Raises:
        FactComputationError: If two drawdowns share an ID, an ID gives no fact ID, or linked
            plus unlinked differs from the registered contingency used.
    """
    currency = inputs.record("contract", Contract).currency
    drawdowns = inputs.records(DRAWDOWN_DATASET, ContingencyDrawdown)
    by_id = _drawdown_facts(drawdowns, currency)
    split = contingency.split_drawdowns(drawdowns)
    if USED_ID in registry and not contingency.totals_agree(split, registry.get(USED_ID).value):
        msg = (
            f"linked {split.linked_total} plus unlinked {split.unlinked_total} differs from "
            f"{USED_ID} {registry.get(USED_ID).value}"
        )
        raise FactComputationError(msg)
    return (
        *by_id.values(),
        _total(LINKED_ID, split.linked, split.linked_total, by_id, currency),
        _total(UNLINKED_ID, split.unlinked, split.unlinked_total, by_id, currency),
    )


def _signals(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
    """Return one category 7 Signal per unlinked drawdown."""
    drawdowns = inputs.records(DRAWDOWN_DATASET, ContingencyDrawdown)
    return tuple(
        SignalProposal(
            category=SignalCategory.DATA_QUALITY,
            anchors=SignalAnchors(drawdown_ids=(drawdown.drawdown_id,)),
            citations=(
                FactCitation(fact_id=drawdown_fact_id(drawdown.drawdown_id)),
                FactCitation(fact_id=UNLINKED_ID),
            ),
            week=inputs.week,
            level=UNLINKED_DRAWDOWN_LEVEL,
            description=(
                f"Contingency drawdown {drawdown.drawdown_id} is not linked to a Work Item, "
                "Risk or Dependency"
            ),
        )
        for drawdown in contingency.split_drawdowns(drawdowns).unlinked
    )


COMPUTE: Final = ComputeStep(
    key=KEY, order=ORDER, datasets=DATASETS, facts=_facts, signals=_signals
)
"""The contingency compute step, discovered by its module name."""
