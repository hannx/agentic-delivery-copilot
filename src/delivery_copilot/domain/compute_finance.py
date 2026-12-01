"""Compute step ``finance``: Margin vs Plan, burn, forecast and Milestone exposure (FR-13).

Registers, for the Program and each configured Workstream, Planned Value to date, Earned
Value (by the configured crediting rule, 0/100 or 50/50), Actual Cost, budget, burn vs plan
and EAC; for the Program also the contract value, approved Change Requests, contingency
reserve, used and remaining, planned and forecast margin and Margin vs Plan; and per
Milestone the penalty exposure and bonus at risk, with their Program totals. A figure that
is undefined (EAC without Earned Value, burn without Planned Value, a Milestone term the
contract does not set) is not registered.

Its Signal check raises one category 3 (systemic overspend) Signal per Workstream whose
burn vs plan is more than the configured threshold over plan. The Signal is anchored to the
Workstream and to its Work Items at local burn: hours logged up to the run week at least the
configured ``alert_burn_ratio`` times their Estimate (FR-29).
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Final

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.context import Milestone
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference, fact_id
from delivery_contracts.finance import (
    ApprovedChangeRequest,
    ContingencyDrawdown,
    ContingencyReserve,
    Contract,
    PlannedValueEntry,
    RateCardEntry,
    WorkstreamBudget,
)
from delivery_contracts.program import Program
from delivery_contracts.program_config import CreditingRule
from delivery_contracts.signals import FactCitation, SignalProposal
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain import finance
from delivery_copilot.domain.compute import ComputeInputs, ComputeStep
from delivery_copilot.domain.errors import FactComputationError

KEY: Final = "finance"
ORDER: Final = 200
PROGRAM_SCOPE: Final = ("program",)
PERCENT: Final = Decimal(100)

DATASETS: Final = (
    "program",
    "work_items",
    "contract",
    "rate_card",
    "workstream_budgets",
    "planned_value",
    "contingency_reserve",
    "contingency_drawdowns",
    "change_requests",
    "milestones",
)
"""Every dataset the finance facts are computed from."""


def workstream_scope(workstream_id: str) -> tuple[str, ...]:
    """The fact ID scope of a Workstream: ``workstream.<slug>``."""
    return ("workstream", workstream_id)


def milestone_scope(milestone_id: str) -> tuple[str, ...]:
    """The fact ID scope of a Milestone: ``milestone.<slug>``."""
    return ("milestone", milestone_id)


@dataclass(frozen=True)
class _Records:
    """The week's finance records, typed, and the run's week."""

    week: int
    rule: CreditingRule
    program: Program
    contract: Contract
    reserve: ContingencyReserve
    work_items: tuple[WorkItem, ...]
    rate_card: tuple[RateCardEntry, ...]
    budgets: tuple[WorkstreamBudget, ...]
    plan: tuple[PlannedValueEntry, ...]
    drawdowns: tuple[ContingencyDrawdown, ...]
    change_requests: tuple[ApprovedChangeRequest, ...]
    milestones: tuple[Milestone, ...]

    @classmethod
    def of(cls, inputs: ComputeInputs) -> _Records:
        return cls(
            week=inputs.week,
            rule=inputs.config.earned_value.crediting_rule,
            program=inputs.record("program", Program),
            contract=inputs.record("contract", Contract),
            reserve=inputs.record("contingency_reserve", ContingencyReserve),
            work_items=inputs.records("work_items", WorkItem),
            rate_card=inputs.records("rate_card", RateCardEntry),
            budgets=inputs.records("workstream_budgets", WorkstreamBudget),
            plan=inputs.records("planned_value", PlannedValueEntry),
            drawdowns=inputs.records("contingency_drawdowns", ContingencyDrawdown),
            change_requests=inputs.records("change_requests", ApprovedChangeRequest),
            milestones=inputs.records("milestones", Milestone),
        )


@dataclass
class _Facts:
    """Collects the step's facts; every money fact is in the contract's currency."""

    currency: str
    facts: list[Fact] = field(default_factory=list)

    def add(  # noqa: PLR0913  # one keyword per part of a fact
        self,
        namespace: str,
        scope: Sequence[str],
        value: Decimal,
        *,
        unit: FactUnit = FactUnit.MONEY,
        sources: Iterable[SourceReference] = (),
        derived_from: Iterable[str] = (),
    ) -> str:
        """Collect one fact and return its ID.

        Raises:
            FactComputationError: If the week's IDs give no valid or no unique fact ID (e.g.
                two Milestones with one ID), or the fact is invalid.
        """
        try:
            identifier = fact_id(namespace, *scope)
            fact = Fact.model_validate(
                {
                    "fact_id": identifier,
                    "value": value,
                    "unit": unit,
                    "currency": self.currency if unit is FactUnit.MONEY else None,
                    "sources": tuple(sources),
                    "derived_from": tuple(derived_from),
                }
            )
        except ValueError as error:  # includes pydantic's ValidationError
            msg = f"cannot record a {namespace} fact for {', '.join(scope)}: {error}"
            raise FactComputationError(msg) from error
        if self.has(identifier):
            msg = f"fact {identifier} is already computed: two source records share its ID"
            raise FactComputationError(msg)
        self.facts.append(fact)
        return identifier

    def has(self, identifier: str) -> bool:
        """Whether a fact with this ID was collected."""
        return any(fact.fact_id == identifier for fact in self.facts)

    def value(self, identifier: str) -> Decimal:
        """Return the unrounded value of a collected fact."""
        return next(fact.value for fact in self.facts if fact.fact_id == identifier)


def _unique(ids: Iterable[str]) -> tuple[str, ...]:
    """Each record ID once, in first-seen order, so a repeated source record is cited once."""
    return tuple(dict.fromkeys(ids))


def _budget(records: _Records, workstream_id: str | None) -> tuple[Decimal, tuple[str, ...]]:
    """Return the scope's budget and the budget records it comes from."""
    if workstream_id is None:
        total = sum((budget.budget for budget in records.budgets), finance.ZERO)
        return total, _unique(budget.workstream_id for budget in records.budgets)
    found = [budget for budget in records.budgets if budget.workstream_id == workstream_id]
    if len(found) > 1:
        msg = f"Workstream {workstream_id} has {len(found)} budget records; expected one"
        raise FactComputationError(msg)
    if not found:
        msg = f"Workstream {workstream_id} has no budget record"
        raise FactComputationError(msg)
    return found[0].budget, (workstream_id,)


def _add_scope(facts: _Facts, records: _Records, workstream_id: str | None) -> None:
    """Register PV, EV, AC, budget, burn and EAC of the Program or one Workstream."""
    scope = PROGRAM_SCOPE if workstream_id is None else workstream_scope(workstream_id)
    items = [
        item
        for item in records.work_items
        if workstream_id is None or item.workstream_id == workstream_id
    ]
    amount, budget_ids = _budget(records, workstream_id)
    totals = finance.scope_totals(
        items,
        records.plan,
        records.rate_card,
        budget=amount,
        start=records.program.start_date,
        week=records.week,
        rule=records.rule,
    )
    work = SourceReference(dataset="work_items", workstream_id=workstream_id)
    plan = SourceReference(dataset="planned_value", workstream_id=workstream_id)
    budget_source = SourceReference(dataset="workstream_budgets", record_ids=budget_ids)
    budget = facts.add("budget", scope, totals.budget, sources=(budget_source,))
    planned = facts.add("planned_value", scope, totals.planned_value, sources=(plan, work))
    earned = facts.add("earned_value", scope, totals.earned_value, sources=(plan, work))
    rates = SourceReference(dataset="rate_card")
    cost = facts.add("actual_cost", scope, totals.actual_cost, sources=(work, rates))
    burn = finance.burn_vs_plan(totals.actual_cost, totals.planned_value)
    if burn is not None:
        facts.add("burn_vs_plan", scope, burn, unit=FactUnit.PERCENT, derived_from=(cost, planned))
    eac = finance.estimate_at_completion(totals.budget, totals.actual_cost, totals.earned_value)
    if eac is not None:
        facts.add("eac", scope, eac, derived_from=(budget, cost, earned))


def _add_income(facts: _Facts, records: _Records) -> tuple[str, str]:
    """Register the contract value and approved Change Requests; return their IDs."""
    contract_ids = (records.contract.contract_id,)
    contract = facts.add(
        "contract_value",
        PROGRAM_SCOPE,
        records.contract.contract_value,
        sources=(SourceReference(dataset="contract", record_ids=contract_ids),),
    )
    change_ids = _unique(change.change_request_id for change in records.change_requests)
    changes = facts.add(
        "approved_change_requests",
        PROGRAM_SCOPE,
        finance.income(finance.ZERO, records.change_requests),
        sources=(SourceReference(dataset="change_requests", record_ids=change_ids),),
    )
    return contract, changes


def _add_contingency(facts: _Facts, records: _Records) -> tuple[str, str]:
    """Register contingency reserve, used and remaining; return the reserve and remaining IDs."""
    reserve_ids = (records.reserve.program_id,)
    reserve = facts.add(
        "contingency_reserve",
        PROGRAM_SCOPE,
        records.reserve.amount,
        sources=(SourceReference(dataset="contingency_reserve", record_ids=reserve_ids),),
    )
    used_amount = finance.contingency_used(records.drawdowns)
    drawdown_ids = _unique(drawdown.drawdown_id for drawdown in records.drawdowns)
    used = facts.add(
        "contingency_used",
        PROGRAM_SCOPE,
        used_amount,
        sources=(SourceReference(dataset="contingency_drawdowns", record_ids=drawdown_ids),),
    )
    remaining = facts.add(
        "contingency_remaining",
        PROGRAM_SCOPE,
        records.reserve.amount - used_amount,
        derived_from=(reserve, used),
    )
    return reserve, remaining


def _add_margins(facts: _Facts, records: _Records) -> None:
    """Register planned margin and, once EAC is defined, forecast margin and Margin vs Plan."""
    contract, changes = _add_income(facts, records)
    reserve, remaining = _add_contingency(facts, records)
    total_income = facts.value(contract) + facts.value(changes)
    budget = fact_id("budget", *PROGRAM_SCOPE)
    planned_amount = finance.planned_margin(total_income, facts.value(budget), facts.value(reserve))
    planned = facts.add(
        "planned_margin",
        PROGRAM_SCOPE,
        planned_amount,
        derived_from=(contract, changes, budget, reserve),
    )
    eac = fact_id("eac", *PROGRAM_SCOPE)
    if not facts.has(eac):
        return
    forecast_amount = finance.forecast_margin(
        total_income, facts.value(eac), facts.value(remaining)
    )
    forecast = facts.add(
        "forecast_margin",
        PROGRAM_SCOPE,
        forecast_amount,
        derived_from=(contract, changes, eac, remaining),
    )
    facts.add(
        "margin_vs_plan",
        PROGRAM_SCOPE,
        finance.margin_vs_plan(forecast_amount, planned_amount),
        derived_from=(forecast, planned),
    )


def _add_exposure(facts: _Facts, records: _Records) -> None:
    """Register each Milestone's penalty exposure and bonus at risk, and the Program totals."""
    penalties: list[tuple[str, Decimal]] = []
    bonuses: list[tuple[str, Decimal]] = []
    for milestone in records.milestones:
        exposure = finance.milestone_exposure(milestone)
        source = SourceReference(dataset="milestones", record_ids=(milestone.milestone_id,))
        scope = milestone_scope(milestone.milestone_id)
        if exposure.penalty is not None:
            name = facts.add("penalty_exposure", scope, exposure.penalty, sources=(source,))
            penalties.append((name, exposure.penalty))
        if exposure.bonus is not None:
            name = facts.add("bonus_at_risk", scope, exposure.bonus, sources=(source,))
            bonuses.append((name, exposure.bonus))
    for namespace, parts in (("penalty_exposure", penalties), ("bonus_at_risk", bonuses)):
        total = sum((value for _, value in parts), finance.ZERO)
        if parts:
            facts.add(namespace, PROGRAM_SCOPE, total, derived_from=(name for name, _ in parts))
        else:
            facts.add(
                namespace, PROGRAM_SCOPE, total, sources=(SourceReference(dataset="milestones"),)
            )


def _facts(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[Fact]:
    """Return the finance facts of the week.

    Raises:
        FactComputationError: If a configured Workstream has no budget, or a Work Item's
            role has no cost rate.
    """
    records = _Records.of(inputs)
    facts = _Facts(currency=records.contract.currency)
    _add_scope(facts, records, None)
    for workstream in inputs.config.workstreams:
        _add_scope(facts, records, workstream.workstream_id)
    _add_margins(facts, records)
    _add_exposure(facts, records)
    return facts.facts


def _overspend(
    inputs: ComputeInputs, registry: FactRegistry, workstream_id: str
) -> SignalProposal | None:
    scope = workstream_scope(workstream_id)
    burn_id = fact_id("burn_vs_plan", *scope)
    threshold = inputs.config.thresholds.workstream_overspend
    if burn_id not in registry or not finance.is_overspent(registry.get(burn_id).value, threshold):
        return None
    limit = f"{(threshold * PERCENT).normalize():f}%"
    burning = finance.local_burn_work_item_ids(
        inputs.records("work_items", WorkItem),
        workstream_id,
        week=inputs.week,
        ratio=inputs.config.thresholds.alert_burn_ratio,
    )
    return SignalProposal(
        category=SignalCategory.SYSTEMIC_OVERSPEND,
        anchors=SignalAnchors(work_item_ids=burning, workstream_ids=(workstream_id,)),
        citations=(
            FactCitation(fact_id=burn_id),
            FactCitation(fact_id=fact_id("actual_cost", *scope)),
            FactCitation(fact_id=fact_id("planned_value", *scope)),
        ),
        week=inputs.week,
        level=RiskLevel.HIGH,
        description=f"Workstream {workstream_id} cost burn is more than {limit} over plan to date",
    )


def _signals(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
    """Return one category 3 Signal per configured Workstream that is overspent."""
    found = (_overspend(inputs, registry, ws.workstream_id) for ws in inputs.config.workstreams)
    return tuple(proposal for proposal in found if proposal is not None)


COMPUTE: Final = ComputeStep(
    key=KEY, order=ORDER, datasets=DATASETS, facts=_facts, signals=_signals
)
"""The finance compute step, discovered by its module name."""
