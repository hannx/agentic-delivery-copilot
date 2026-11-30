"""Compute step ``evm``: the rest of the EVM set and Earned Schedule (FR-14).

Runs after ``finance`` and reads its Planned Value, Earned Value, Actual Cost and EAC facts
from the registry (never registering them again). Registers, for the Program and each
configured Workstream, Cost and Schedule Variance, CPI, SPI, ETC, Earned Schedule, SV(t)
and SPI(t). A figure that is undefined (CPI without Earned Value, SPI without Planned Value,
ETC without EAC, Earned Schedule without a plan) is not registered.

Its Signal check raises one category 5 Signal (forecast slip) per Workstream whose SV(t) is
at least the configured number of weeks behind. It cites only the time-based facts (SV(t),
SPI(t), Earned Schedule), never money SV or SPI, which hide a late project near completion.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Final

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference, fact_id
from delivery_contracts.finance import PlannedValueEntry
from delivery_contracts.program import Program
from delivery_contracts.signals import FactCitation, Signal, SignalProposal
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain import evm
from delivery_copilot.domain.compute import ComputeInputs, ComputeStep
from delivery_copilot.domain.compute_finance import DATASETS, PROGRAM_SCOPE, workstream_scope
from delivery_copilot.domain.errors import FactComputationError

KEY: Final = "evm"
ORDER: Final = 300

NAMESPACES: Final = (
    "cost_variance",
    "schedule_variance",
    "cpi",
    "spi",
    "etc",
    "earned_schedule",
    "schedule_variance_time",
    "spi_time",
)
"""The fact namespaces this step registers (Story 2.5)."""

FINANCE_INPUTS: Final = ("planned_value", "earned_value", "actual_cost")
"""Finance facts every scope needs before its EVM figures can be computed."""


@dataclass
class _Facts:
    """Collects the step's facts; every money fact is in the run's currency."""

    currency: str | None
    """The registry's currency (set by the finance facts the step needs)."""
    scope: tuple[str, ...]
    facts: list[Fact] = field(default_factory=list)

    def add(
        self,
        namespace: str,
        value: Decimal,
        unit: FactUnit,
        *,
        derived_from: Sequence[str],
        sources: Sequence[SourceReference] = (),
    ) -> str:
        """Collect one fact of the current scope and return its ID.

        Raises:
            FactComputationError: If the fact is invalid.
        """
        try:
            fact = Fact.model_validate(
                {
                    "fact_id": fact_id(namespace, *self.scope),
                    "value": value,
                    "unit": unit,
                    "currency": self.currency if unit is FactUnit.MONEY else None,
                    "sources": tuple(sources),
                    "derived_from": tuple(derived_from),
                }
            )
        except ValueError as error:  # includes pydantic's ValidationError
            msg = f"cannot record a {namespace} fact for {', '.join(self.scope)}: {error}"
            raise FactComputationError(msg) from error
        self.facts.append(fact)
        return fact.fact_id


def is_schedule_signal(signal: Signal) -> bool:
    """Whether ``signal`` is a schedule Signal of this step: category 5 citing an SV(t) fact.

    Other checks (e.g. RAID) also raise category 5 Signals; only this step cites SV(t).
    """
    return signal.category is SignalCategory.RISK_AND_STATUS and any(
        isinstance(citation, FactCitation)
        and citation.fact_id.startswith("schedule_variance_time.")
        for citation in signal.citations
    )


def _finance_ids(registry: FactRegistry, scope: tuple[str, ...]) -> tuple[str, str, str]:
    """Return the scope's PV, EV and AC fact IDs.

    Raises:
        FactComputationError: If the finance step did not register them.
    """
    planned, earned, cost = (fact_id(namespace, *scope) for namespace in FINANCE_INPUTS)
    if any(name not in registry for name in (planned, earned, cost)):
        subject = "the Program" if scope == PROGRAM_SCOPE else f"Workstream {scope[-1]}"
        msg = (
            f"Planned Value, Earned Value and Actual Cost are not computed for {subject} "
            "in this run, so its EVM and Earned Schedule figures cannot be computed."
        )
        raise FactComputationError(msg)
    return planned, earned, cost


def _add_money_figures(
    facts: _Facts, registry: FactRegistry, planned: str, earned: str, cost: str
) -> None:
    """Register CV, SV, CPI, SPI and ETC of the scope."""
    pv, ev, ac = (registry.get(name).value for name in (planned, earned, cost))
    facts.add(
        "cost_variance", evm.cost_variance(ev, ac), FactUnit.MONEY, derived_from=(earned, cost)
    )
    facts.add(
        "schedule_variance",
        evm.schedule_variance(ev, pv),
        FactUnit.MONEY,
        derived_from=(earned, planned),
    )
    cpi = evm.cost_performance_index(ev, ac)
    if cpi is not None:
        facts.add("cpi", cpi, FactUnit.RATIO, derived_from=(earned, cost))
    spi = evm.schedule_performance_index(ev, pv)
    if spi is not None:
        facts.add("spi", spi, FactUnit.RATIO, derived_from=(earned, planned))
    eac = fact_id("eac", *facts.scope)
    if eac in registry:
        etc = evm.estimate_to_complete(registry.get(eac).value, ac)
        if etc is not None:
            facts.add("etc", etc, FactUnit.MONEY, derived_from=(eac, cost))


def _completed(
    plan: Sequence[PlannedValueEntry],
    items: Sequence[WorkItem],
    cumulative: tuple[Decimal, ...],
    earned: Decimal,
    start: date,
) -> int | None:
    """Return the scope's completion week once it has earned its whole plan, else None."""
    if earned < cumulative[-1]:
        return None
    ids = {item.work_item_id for item in items}
    earning = {
        entry.work_item_id for entry in plan if entry.work_item_id in ids and entry.planned_value
    }
    return evm.completion_week(start, items, earning)


def _add_schedule_figures(  # noqa: PLR0913  # the scope's records, its EV fact and the time
    facts: _Facts,
    registry: FactRegistry,
    plan: Sequence[PlannedValueEntry],
    items: Sequence[WorkItem],
    earned: str,
    *,
    workstream_id: str | None,
    week: int,
    start: date,
) -> None:
    """Register Earned Schedule, SV(t) and SPI(t) of the scope, when it has a plan.

    Actual Time is the run week, or the scope's completion week once it is fully earned.
    """
    scope_items = [
        item for item in items if workstream_id is None or item.workstream_id == workstream_id
    ]
    cumulative = evm.cumulative_planned_value(plan, {item.work_item_id for item in scope_items})
    earned_value = registry.get(earned).value
    es = evm.earned_schedule(cumulative, earned_value)
    if es is None:
        return
    work = SourceReference(dataset="work_items", workstream_id=workstream_id)
    es_id = facts.add(
        "earned_schedule",
        es,
        FactUnit.WEEKS,
        derived_from=(earned,),
        sources=(SourceReference(dataset="planned_value", workstream_id=workstream_id), work),
    )
    completed = _completed(plan, scope_items, cumulative, earned_value, start)
    at = evm.actual_time(week, completed=completed)
    stopped = () if completed is None else (work,)  # AT came from the Done dates
    facts.add(
        "schedule_variance_time",
        evm.schedule_variance_time(es, at),
        FactUnit.WEEKS,
        derived_from=(es_id,),
        sources=stopped,
    )
    facts.add(
        "spi_time", evm.spi_time(es, at), FactUnit.RATIO, derived_from=(es_id,), sources=stopped
    )


def _facts(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
    """Return the EVM and Earned Schedule facts of the Program and each Workstream.

    Raises:
        FactComputationError: If the finance step's PV, EV or AC facts are not registered.
    """
    plan = inputs.records("planned_value", PlannedValueEntry)
    items = inputs.records("work_items", WorkItem)
    start = inputs.record("program", Program).start_date
    scopes: list[tuple[str | None, tuple[str, ...]]] = [(None, PROGRAM_SCOPE)]
    scopes += [
        (ws.workstream_id, workstream_scope(ws.workstream_id)) for ws in inputs.config.workstreams
    ]
    collected: list[Fact] = []
    for workstream_id, scope in scopes:
        planned, earned, cost = _finance_ids(registry, scope)
        facts = _Facts(currency=registry.currency, scope=scope)
        _add_money_figures(facts, registry, planned, earned, cost)
        _add_schedule_figures(
            facts,
            registry,
            plan,
            items,
            earned,
            workstream_id=workstream_id,
            week=inputs.week,
            start=start,
        )
        collected.extend(facts.facts)
    return collected


def _schedule_slip(
    inputs: ComputeInputs, registry: FactRegistry, workstream_id: str
) -> SignalProposal | None:
    scope = workstream_scope(workstream_id)
    variance_id = fact_id("schedule_variance_time", *scope)
    threshold = inputs.config.thresholds.schedule_slip_weeks
    if variance_id not in registry:
        return None
    if not evm.is_behind_schedule(registry.get(variance_id).value, threshold):
        return None
    limit = f"{threshold.normalize():f}"
    unit = "week" if threshold == 1 else "weeks"
    return SignalProposal(
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(workstream_ids=(workstream_id,)),
        citations=(
            FactCitation(fact_id=variance_id),
            FactCitation(fact_id=fact_id("spi_time", *scope)),
            FactCitation(fact_id=fact_id("earned_schedule", *scope)),
        ),
        week=inputs.week,
        level=RiskLevel.HIGH,
        description=(
            f"Workstream {workstream_id} is at least {limit} {unit} behind schedule "
            "by Earned Schedule"
        ),
    )


def _signals(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
    """Return one category 5 Signal per configured Workstream slipping past the threshold."""
    found = (_schedule_slip(inputs, registry, ws.workstream_id) for ws in inputs.config.workstreams)
    return tuple(proposal for proposal in found if proposal is not None)


COMPUTE: Final = ComputeStep(
    key=KEY, order=ORDER, datasets=DATASETS, facts=_facts, signals=_signals
)
"""The EVM and Earned Schedule compute step, discovered by its module name."""
