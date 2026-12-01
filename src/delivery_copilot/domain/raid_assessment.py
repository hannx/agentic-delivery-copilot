"""Turn the Risk Analyst's proposal into scored Risks, Risk IDs and Escalations (FR-12, G-8).

The analyst proposes only a likelihood and an impact (1 to 5, or a range) with the anchors
it applied. Code computes the rest with ``domain/risk.py`` and the Program's risk matrix:

- Where a Risk is anchored to a Milestone, code computes the impact from the data (the
  Milestone's delay, penalty and bonus, as for code-detected Risks). The analyst's impact is
  used only where it is higher: each end of its range is lifted to the code value, and the
  analyst "raised" the impact when its top is above it. Both values are kept.
- The Risk Score and level (or their ranges, "DM to decide" when the levels differ), the
  any-5 lift and the evidence strength of its Citations.
- Each Risk becomes a category 5 Signal whose code-assigned Signal ID is its Risk ID; the
  Signal takes the top of its level range. Risk IDs continue after the highest ordinal of
  this week's code Signals provisionally; the run's merge (``run_signals``) gives the final
  ID, which is the ID of the Signal it merged into when it links a code Signal.
- A Risk whose level, or the top of its level range, is Critical is a proposed Escalation.

The analyst's own Signals (for example a contradicted Assumption) get IDs after the Risks;
code sets their level from the configured likelihood of a contradicted Assumption and the
impact from the data (or the configured impact).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Final

from delivery_contracts.analyst_output import AnalystSignal, SuspectedInjection
from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.context import Dependency, Milestone
from delivery_contracts.facts import FactRegistry
from delivery_contracts.program_config import RiskMatrix
from delivery_contracts.raid import (
    RagStatusProposal,
    RaidEntryProposal,
    RaidType,
    RiskAnalystOutput,
)
from delivery_contracts.signals import Citation, FactCitation, Signal, SignalProposal
from delivery_copilot.domain.compute_raid import CONTRACT_VALUE_FACT, milestone_consequence
from delivery_copilot.domain.risk import (
    EvidenceItem,
    EvidenceStrength,
    ImpactAnchor,
    ImpactAssessment,
    RatingRange,
    RiskRatingRange,
    assess_impact,
    evidence_strength,
    score_risk,
    score_risk_range,
)
from delivery_copilot.domain.signals import assign_signal_id

RISK_PART: Final = "risk"
"""The part of the run the Risk Analyst does (its agent step); the RAID section reads it."""
ORDINAL_PART: Final = slice(8, 11)
"""Where the ordinal sits in a Signal ID ``SIG-<week>-<ordinal>``."""
WEEK_PART: Final = slice(4, 7)
RANGE_DASH: Final = "\N{EN DASH}"


@dataclass(frozen=True)
class ImpactComparison:
    """The impact computed from the data, the analyst's, and the one used.

    Attributes:
        code: The impact code computed from an anchored Milestone; None when none is
            quantifiable.
        analyst: The analyst's impact (a range when it gave one).
        effective: The impact used for the score: the analyst's, each end lifted to the
            code value.
    """

    code: ImpactAssessment | None
    analyst: RatingRange
    effective: RatingRange

    @property
    def raised(self) -> bool:
        """Whether the analyst argued an impact higher than the one computed from the data."""
        return self.code is not None and self.analyst.high > self.code.impact


@dataclass(frozen=True)
class AssessedRisk:
    """A Risk the analyst proposed, scored by code.

    Attributes:
        risk_id: The Risk ID: the code-assigned ``signal_id`` of its Signal (AD-16).
        entry: The analyst's proposal, with its anchors and basis-labelled reasons.
        likelihood: The analyst's likelihood.
        impact: The code, analyst and effective impact.
        rating: Risk Score range and level range, computed by code.
        evidence: Evidence strength of its Citations, counted by code.
        signal: Its category 5 Signal.
        any_five: Whether the any-5 rule lifted any cell of its range above its band.
    """

    risk_id: str
    entry: RaidEntryProposal
    likelihood: RatingRange
    impact: ImpactComparison
    rating: RiskRatingRange
    evidence: EvidenceStrength
    signal: Signal
    any_five: bool = False

    @property
    def escalation(self) -> bool:
        """Whether the Risk is a proposed Escalation: its level, or the top of it, is Critical."""
        return self.rating.highest_level is RiskLevel.CRITICAL


@dataclass(frozen=True)
class RiskAssessment:
    """Everything code made of one Risk Analyst output."""

    risks: tuple[AssessedRisk, ...] = ()
    issues: tuple[RaidEntryProposal, ...] = ()
    signals: tuple[Signal, ...] = ()
    """The analyst's own Signals (e.g. contradicted Assumptions), with code-assigned IDs."""
    rag_statuses: tuple[RagStatusProposal, ...] = ()
    suspected_injections: tuple[SuspectedInjection, ...] = ()

    @property
    def escalations(self) -> tuple[AssessedRisk, ...]:
        """The Risks proposed as Escalations, in order."""
        return tuple(risk for risk in self.risks if risk.escalation)

    @property
    def all_signals(self) -> tuple[Signal, ...]:
        """Every Signal of the output: the Risks' first, then the analyst's own."""
        return (*(risk.signal for risk in self.risks), *self.signals)


def score_text(rating: RiskRatingRange) -> str:
    """The Risk Score as shown: ``12``, or ``12`` en dash ``16`` for a range."""
    if rating.min_score == rating.max_score:
        return str(rating.min_score)
    return f"{rating.min_score}{RANGE_DASH}{rating.max_score}"


def level_text(rating: RiskRatingRange) -> str:
    """The level as shown: ``Elevated``, or ``Elevated to High`` for a level range."""
    if not rating.dm_to_decide:
        return rating.highest_level.value
    return f"{rating.lowest_level.value} to {rating.highest_level.value}"


def first_free_ordinal(code_signals: Iterable[Signal], week: int) -> int:
    """The first Signal ordinal of ``week`` after every code Signal first detected in it."""
    ordinals = [
        int(signal.signal_id[ORDINAL_PART])
        for signal in code_signals
        if int(signal.signal_id[WEEK_PART]) == week
    ]
    return max(ordinals, default=0) + 1


@dataclass(frozen=True)
class _Context:
    week: int
    matrix: RiskMatrix
    milestones: Mapping[str, Milestone]
    dependencies: Mapping[str, Dependency]
    registry: FactRegistry


def _milestone_ids(anchors: SignalAnchors, context: _Context) -> tuple[str, ...]:
    """The anchored Milestones and the Milestone of each anchored Dependency, each once."""
    via_dependencies = (
        dependency.milestone_id
        for dependency_id in anchors.dependency_ids
        if (dependency := context.dependencies.get(dependency_id)) is not None
        and dependency.milestone_id is not None
    )
    return tuple(dict.fromkeys((*anchors.milestone_ids, *via_dependencies)))


def _code_impact(anchors: SignalAnchors, context: _Context) -> ImpactAssessment | None:
    """The highest impact the data gives for any Milestone the finding is anchored to.

    A Milestone counts when it is anchored directly or is the Milestone of an anchored
    Dependency, as for code-detected Risks.
    """
    best: ImpactAssessment | None = None
    for milestone_id in _milestone_ids(anchors, context):
        milestone = context.milestones.get(milestone_id)
        if milestone is None:
            continue
        consequence = milestone_consequence(milestone, context.registry)
        found = assess_impact(consequence, context.matrix.impact_anchors)
        if found is not None and (best is None or found.impact > best.impact):
            best = found
    return best


def _impact(entry: RaidEntryProposal, code: ImpactAssessment | None) -> ImpactComparison:
    rating = entry.impact
    if rating is None:  # pragma: no cover - a Risk always has an impact (contract)
        msg = "a Risk needs an impact"
        raise ValueError(msg)
    analyst = RatingRange(rating.low, rating.top)
    floor = 0 if code is None else code.impact
    effective = RatingRange(max(analyst.low, floor), max(analyst.high, floor))
    return ImpactComparison(code=code, analyst=analyst, effective=effective)


def _likelihood(entry: RaidEntryProposal) -> RatingRange:
    rating = entry.likelihood
    if rating is None:  # pragma: no cover - a Risk always has a likelihood (contract)
        msg = "a Risk needs a likelihood"
        raise ValueError(msg)
    return RatingRange(rating.low, rating.top)


def _citations(
    entry: RaidEntryProposal, code: ImpactAssessment | None, registry: FactRegistry
) -> tuple[Citation, ...]:
    citations: list[Citation] = list(entry.citations)
    money = code is not None and code.anchor is ImpactAnchor.MILESTONE_MONEY
    if money and CONTRACT_VALUE_FACT in registry:
        citations.append(FactCitation(fact_id=CONTRACT_VALUE_FACT))
    return tuple(dict.fromkeys(citations))


def _assess_risk(entry: RaidEntryProposal, ordinal: int, context: _Context) -> AssessedRisk:
    code = _code_impact(entry.anchors, context)
    likelihood = _likelihood(entry)
    impact = _impact(entry, code)
    rating = score_risk_range(likelihood, impact.effective, context.matrix)
    citations = _citations(entry, code, context.registry)
    description = f"{entry.description.text} Risk Score {score_text(rating)}, {level_text(rating)}."
    proposal = SignalProposal(
        category=SignalCategory.RISK_AND_STATUS,
        anchors=entry.anchors,
        citations=citations,
        week=context.week,
        level=rating.highest_level,
        description=description,
    )
    signal = assign_signal_id(proposal, ordinal=ordinal)
    return AssessedRisk(
        risk_id=signal.signal_id,
        entry=entry,
        likelihood=likelihood,
        impact=impact,
        rating=rating,
        evidence=evidence_strength(EvidenceItem(citation) for citation in citations),
        signal=signal,
        any_five=any(
            score_risk(cell_likelihood, cell_impact, context.matrix).any_five_applied
            for cell_likelihood in likelihood.values
            for cell_impact in impact.effective.values
        ),
    )


def _analyst_signal(signal: AnalystSignal, ordinal: int, context: _Context) -> Signal:
    """Number the analyst's Signal; code sets its level (G-8).

    The level is the band of the configured likelihood of a contradicted Assumption times
    the impact the data gives for its Milestones, or the configured impact when none is
    quantifiable.
    """
    matrix = context.matrix
    code = _code_impact(signal.anchors, context)
    impact = matrix.unquantified_impact if code is None else code.impact
    proposal = SignalProposal(
        category=signal.category,
        anchors=signal.anchors,
        citations=signal.reason.citations,
        week=context.week,
        level=score_risk(matrix.contradicted_assumption_likelihood, impact, matrix).level,
        description=signal.reason.text,
    )
    return assign_signal_id(proposal, ordinal=ordinal)


def assess_risk_analyst_output(  # noqa: PLR0913  # the output and what code scores it with
    output: RiskAnalystOutput,
    *,
    week: int,
    matrix: RiskMatrix,
    milestones: Mapping[str, Milestone],
    registry: FactRegistry,
    code_signals: Sequence[Signal],
    dependencies: Mapping[str, Dependency] | None = None,
) -> RiskAssessment:
    """Score the Risk Analyst's output and give its Risks and Signals their IDs.

    Args:
        output: The analyst's validated output.
        week: The run's week.
        matrix: The Program's risk matrix.
        milestones: The week's Milestones by ID, for the impact computed from the data.
        registry: The run's Fact Registry (for the contract value).
        code_signals: This run's code Signals; Risk IDs continue after them.
        dependencies: The week's Dependencies by ID; an anchored Dependency's Milestone
            also gives an impact from the data.

    Raises:
        ValueError: If a Signal ID would need an ordinal above 999.
    """
    context = _Context(
        week=week,
        matrix=matrix,
        milestones=milestones,
        dependencies=dependencies or {},
        registry=registry,
    )
    ordinal = first_free_ordinal(code_signals, week)
    risk_entries = [e for e in output.raid_entries if e.raid_type is RaidType.RISK]
    risks = tuple(
        _assess_risk(entry, ordinal + index, context) for index, entry in enumerate(risk_entries)
    )
    ordinal += len(risks)
    signals = tuple(
        _analyst_signal(signal, ordinal + index, context)
        for index, signal in enumerate(output.signals)
    )
    return RiskAssessment(
        risks=risks,
        issues=tuple(e for e in output.raid_entries if e.raid_type is RaidType.ISSUE),
        signals=signals,
        rag_statuses=output.rag_statuses,
        suspected_injections=output.suspected_injections,
    )
