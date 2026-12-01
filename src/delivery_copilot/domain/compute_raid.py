"""Compute step ``raid``: a category 5 Signal per blocked critical-path Dependency (FR-12).

A Signal-only step. A Dependency that is Blocked and needed by at least one Work Item on the
critical path raises a Risk and status Signal, anchored to the Dependency, its Work Items and
its Milestone. Its level is computed by code from the Program's risk matrix: the configured
likelihood of a blocked Dependency times the impact from the data (the Milestone's delay, or
its penalty and bonus as a share of the contract value), or the configured impact when
nothing is quantifiable. The contract value is read from the finance step's fact, when it is
registered.
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.context import Dependency, DependencyStatus, Milestone
from delivery_contracts.facts import FactRegistry, fact_id
from delivery_contracts.signals import Citation, FactCitation, SignalProposal, WorkItemCitation
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.compute import ComputeInputs, ComputeStep
from delivery_copilot.domain.risk import (
    ImpactAnchor,
    ImpactAssessment,
    ImpactConsequence,
    assess_impact,
    score_risk,
)

KEY: Final = "raid"
ORDER: Final = 500
DATASETS: Final = ("dependencies", "work_items", "milestones")
"""Every dataset the RAID check reads."""

CONTRACT_VALUE_FACT: Final = fact_id("contract_value", "program")
PERCENT: Final = Decimal(100)
SHOWN_PERCENT: Final = Decimal("0.1")
TIMES: Final = "\N{MULTIPLICATION SIGN}"
ANY_FIVE_TEXT: Final = " (lifted by the any-5 rule)"
MONEY_NOT_QUANTIFIED_TEXT: Final = (
    "Milestone penalty and bonus not quantified: contract value not computed this run."
)


def money_at_stake(milestone: Milestone) -> Decimal | None:
    """The Milestone's penalty plus bonus, or None when the contract sets neither."""
    terms = [term for term in (milestone.penalty, milestone.bonus) if term is not None]
    return sum(terms, Decimal(0)) if terms else None


def milestone_consequence(milestone: Milestone | None, registry: FactRegistry) -> ImpactConsequence:
    """What the data says a Milestone's slip would cost: its delay, penalty and bonus.

    The contract value comes from the finance step's ``contract_value.program`` fact, when it
    is registered; a Milestone on time has no quantifiable delay. Shared by every Risk that is
    anchored to a Milestone, so code and analyst Risks get the same impact from the data.
    """
    if milestone is None:
        return ImpactConsequence()
    contract_value = (
        registry.get(CONTRACT_VALUE_FACT).value if CONTRACT_VALUE_FACT in registry else None
    )
    delay = (milestone.forecast_date - milestone.baseline_date).days
    return ImpactConsequence(
        schedule_delay_days=delay if delay > 0 else None,  # on time: not quantifiable
        money_at_stake=money_at_stake(milestone),
        contract_value=contract_value,
    )


def _money_gap(milestone: Milestone | None, registry: FactRegistry) -> str:
    """A clause saying the Milestone's money terms were not weighed, when that is so."""
    if milestone is None or money_at_stake(milestone) is None or CONTRACT_VALUE_FACT in registry:
        return ""
    return f" {MONEY_NOT_QUANTIFIED_TEXT}"


def measured_text(assessment: ImpactAssessment) -> str:
    """The anchor and its measure as shown: days late, or the share of budget or contract value."""
    if assessment.anchor is ImpactAnchor.SCHEDULE_DELAY:
        days = "day" if assessment.measure == 1 else "days"
        return f"{assessment.anchor.value}, {assessment.measure} {days}"
    whole = "contract value" if assessment.anchor is ImpactAnchor.MILESTONE_MONEY else "budget"
    shown = (assessment.measure * PERCENT).quantize(SHOWN_PERCENT, rounding=ROUND_HALF_UP)
    return f"{assessment.anchor.value}, {shown}% of {whole}"


def _anchor_text(assessment: ImpactAssessment | None, configured_impact: int) -> str:
    if assessment is None:
        return f"none quantifiable from the data, configured impact {configured_impact}"
    return measured_text(assessment)


def _signal(
    inputs: ComputeInputs,
    registry: FactRegistry,
    dependency: Dependency,
    critical: tuple[str, ...],
    milestones: dict[str, Milestone],
) -> SignalProposal:
    matrix = inputs.config.risk_matrix
    milestone_id = dependency.milestone_id
    milestone = None if milestone_id is None else milestones.get(milestone_id)
    assessment = assess_impact(milestone_consequence(milestone, registry), matrix.impact_anchors)
    impact = matrix.unquantified_impact if assessment is None else assessment.impact
    rated = score_risk(matrix.blocked_dependency_likelihood, impact, matrix)
    citations: list[Citation] = [WorkItemCitation(work_item_id=item) for item in critical]
    if assessment is not None and assessment.anchor is ImpactAnchor.MILESTONE_MONEY:
        citations.append(FactCitation(fact_id=CONTRACT_VALUE_FACT))
    for_milestone = "" if milestone_id is None else f" for Milestone {milestone_id}"
    lifted = ANY_FIVE_TEXT if rated.any_five_applied else ""
    description = (
        f"Dependency {dependency.dependency_id} is Blocked on the critical path "
        f"(Work Items {', '.join(critical)}){for_milestone}: Risk Score {rated.score} = "
        f"likelihood {rated.likelihood} {TIMES} impact {rated.impact}, "
        f"{rated.level.value}{lifted}. Impact anchor: {_anchor_text(assessment, impact)}."
        f"{_money_gap(milestone, registry)}"
    )
    return SignalProposal(
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(
            dependency_ids=(dependency.dependency_id,),
            work_item_ids=dependency.work_item_ids,
            milestone_ids=() if milestone_id is None else (milestone_id,),
        ),
        citations=tuple(citations),
        week=inputs.week,
        level=rated.level,
        description=description,
    )


def _signals(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
    """Return one category 5 Signal per Blocked Dependency with a critical-path Work Item."""
    on_critical_path = {
        item.work_item_id
        for item in inputs.records("work_items", WorkItem)
        if item.on_critical_path
    }
    milestones = {
        milestone.milestone_id: milestone for milestone in inputs.records("milestones", Milestone)
    }
    proposals: list[SignalProposal] = []
    for dependency in inputs.records("dependencies", Dependency):
        if dependency.status is not DependencyStatus.BLOCKED:
            continue
        critical = tuple(item for item in dependency.work_item_ids if item in on_critical_path)
        if critical:
            proposals.append(_signal(inputs, registry, dependency, critical, milestones))
    return tuple(proposals)


COMPUTE: Final = ComputeStep(key=KEY, order=ORDER, datasets=DATASETS, signals=_signals)
"""The RAID compute step, discovered by its module name."""
