"""Risk matrix banding, impact anchors and evidence strength, computed by code (FR-12, G-8).

The Risk Score is likelihood times impact, each 1 to 5, and its level is the band of the
Program's risk matrix that holds it; a likelihood or impact of 5 lifts the level to at least
the configured any-5 level. A likelihood or impact given as a range gives a score range and
a level range, marked "DM to decide" when the levels differ. Impact is computed from the
data where a consequence is quantifiable, with the Program's impact-anchor thresholds.
Evidence strength counts independent Citations, their source types and their stance.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from itertools import product
from typing import Final

from delivery_contracts.answer_key import RiskLevel
from delivery_contracts.program_config import RISK_SCALE, ImpactAnchors, RiskMatrix
from delivery_contracts.signals import (
    Citation,
    FactCitation,
    UtteranceCitation,
    WorkItemCitation,
)

MIN_RATING: Final = min(RISK_SCALE)
MAX_RATING: Final = max(RISK_SCALE)


def _check_rating(name: str, value: int) -> None:
    if not MIN_RATING <= value <= MAX_RATING:
        msg = f"{name} must be from {MIN_RATING} to {MAX_RATING}, not {value}"
        raise ValueError(msg)


@dataclass(frozen=True)
class RiskRating:
    """The Risk Score and level of one likelihood and impact.

    Attributes:
        likelihood: 1 to 5.
        impact: 1 to 5.
        score: Likelihood times impact.
        level: The band level, after the any-5 floor.
        any_five_applied: Whether the any-5 floor lifted the level above its band.
    """

    likelihood: int
    impact: int
    score: int
    level: RiskLevel
    any_five_applied: bool


def _band_rank(matrix: RiskMatrix, level: RiskLevel) -> int:
    """The place of a level in band order: 0 for the lowest band."""
    return next(rank for rank, band in enumerate(matrix.bands) if band.level is level)


def _band_level(matrix: RiskMatrix, score: int) -> RiskLevel:
    """The level of the band that holds ``score`` (the config covers every achievable score)."""
    return next(band.level for band in matrix.bands if band.min_score <= score <= band.max_score)


def score_risk(likelihood: int, impact: int, matrix: RiskMatrix) -> RiskRating:
    """Return the Risk Score and level of a likelihood and an impact under the risk matrix.

    Raises:
        ValueError: If the likelihood or impact is not from 1 to 5.
    """
    _check_rating("likelihood", likelihood)
    _check_rating("impact", impact)
    score = likelihood * impact
    level = _band_level(matrix, score)
    floor = matrix.any_five_minimum_level
    lifted = MAX_RATING in (likelihood, impact) and _band_rank(matrix, level) < _band_rank(
        matrix, floor
    )
    return RiskRating(
        likelihood=likelihood,
        impact=impact,
        score=score,
        level=floor if lifted else level,
        any_five_applied=lifted,
    )


@dataclass(frozen=True)
class RatingRange:
    """A likelihood or impact given as a range, both ends included (e.g. 3 to 4).

    Raises:
        ValueError: If an end is not from 1 to 5, or ``low`` is above ``high``.
    """

    low: int
    high: int

    def __post_init__(self) -> None:
        """Refuse ends outside the scale and a low end above the high end."""
        _check_rating("low", self.low)
        _check_rating("high", self.high)
        if self.low > self.high:
            msg = f"low ({self.low}) must not be above high ({self.high})"
            raise ValueError(msg)

    @property
    def values(self) -> range:
        """Every rating in the range."""
        return range(self.low, self.high + 1)


@dataclass(frozen=True)
class RiskRatingRange:
    """The Risk Score range and level range of a likelihood or impact range.

    Attributes:
        min_score: The lowest score of any cell in the range.
        max_score: The highest score of any cell in the range.
        lowest_level: The lowest level of any cell, after the any-5 floor.
        highest_level: The highest level of any cell, after the any-5 floor.

    ``dm_to_decide`` tells whether the range spans more than one level.
    """

    min_score: int
    max_score: int
    lowest_level: RiskLevel
    highest_level: RiskLevel

    @property
    def dm_to_decide(self) -> bool:
        """Whether the levels differ, so the DM decides the level."""
        return self.lowest_level is not self.highest_level


def _as_range(value: RatingRange | int) -> RatingRange:
    return value if isinstance(value, RatingRange) else RatingRange(value, value)


def score_risk_range(
    likelihood: RatingRange | int, impact: RatingRange | int, matrix: RiskMatrix
) -> RiskRatingRange:
    """Return the score and level ranges over every cell of a likelihood and impact range.

    Every integer cell is rated, so the any-5 floor applies on the corners of the range.

    Raises:
        ValueError: If a point value is not from 1 to 5.
    """
    cells = [
        score_risk(cell_likelihood, cell_impact, matrix)
        for cell_likelihood, cell_impact in product(
            _as_range(likelihood).values, _as_range(impact).values
        )
    ]
    ranks = sorted(cells, key=lambda cell: _band_rank(matrix, cell.level))
    return RiskRatingRange(
        min_score=min(cell.score for cell in cells),
        max_score=max(cell.score for cell in cells),
        lowest_level=ranks[0].level,
        highest_level=ranks[-1].level,
    )


class ImpactAnchor(StrEnum):
    """The measurable consequence an impact was computed from."""

    SCHEDULE_DELAY = "critical-path delay against a Milestone"
    COST_EXPOSURE = "cost exposure as a share of Workstream budget"
    MILESTONE_MONEY = "milestone penalty and bonus at stake"


@dataclass(frozen=True)
class ImpactConsequence:
    """What the data says a Risk would cost; a None part is not known.

    Attributes:
        schedule_delay_days: Calendar days a Milestone is forecast late (negative counts as 0).
        cost_exposure: Money at risk on a Workstream.
        workstream_budget: That Workstream's budget.
        money_at_stake: A Milestone's penalty plus bonus.
        contract_value: The contract value.
    """

    schedule_delay_days: int | None = None
    cost_exposure: Decimal | None = None
    workstream_budget: Decimal | None = None
    money_at_stake: Decimal | None = None
    contract_value: Decimal | None = None


@dataclass(frozen=True)
class ImpactAssessment:
    """An impact computed from the data, and the anchor it applied.

    Attributes:
        impact: 1 to 5.
        anchor: The consequence it was computed from.
        measure: Days of delay, or the share (0.03 = 3%) of budget or contract value.
    """

    impact: int
    anchor: ImpactAnchor
    measure: Decimal

    @property
    def share(self) -> Decimal | None:
        """The share of budget or contract value, or None for a schedule delay."""
        return None if self.anchor is ImpactAnchor.SCHEDULE_DELAY else self.measure


def _impact_of(measure: Decimal, thresholds: tuple[Decimal, ...]) -> int:
    """Impact 1 plus one for each threshold the measure reaches."""
    return MIN_RATING + sum(1 for minimum in thresholds if measure >= minimum)


def _share(part: Decimal | None, whole: Decimal | None) -> Decimal | None:
    if part is None or whole is None or whole <= 0:
        return None
    return part / whole


def assess_impact(
    consequence: ImpactConsequence, anchors: ImpactAnchors
) -> ImpactAssessment | None:
    """Return the highest impact quantifiable from the consequence, or None if none is.

    A tie goes to the first anchor in the order schedule delay, cost exposure, money.
    """
    measures: list[tuple[ImpactAnchor, Decimal, tuple[Decimal, ...]]] = []
    if consequence.schedule_delay_days is not None:
        days = Decimal(max(consequence.schedule_delay_days, 0))
        measures.append((ImpactAnchor.SCHEDULE_DELAY, days, anchors.schedule_delay_days))
    cost = _share(consequence.cost_exposure, consequence.workstream_budget)
    if cost is not None:
        measures.append((ImpactAnchor.COST_EXPOSURE, cost, anchors.cost_exposure_share))
    money = _share(consequence.money_at_stake, consequence.contract_value)
    if money is not None:
        measures.append((ImpactAnchor.MILESTONE_MONEY, money, anchors.milestone_money_share))
    best: ImpactAssessment | None = None
    for anchor, measure, thresholds in measures:
        impact = _impact_of(measure, thresholds)
        if best is None or impact > best.impact:
            best = ImpactAssessment(impact=impact, anchor=anchor, measure=measure)
    return best


class Stance(StrEnum):
    """Whether a piece of evidence supports the Risk or speaks against it."""

    CORROBORATES = "corroborates"
    CONTRADICTS = "contradicts"


class EvidenceSourceType(StrEnum):
    """The source type of a Citation, in display order."""

    WORK_ITEM = "Work Item"
    TRANSCRIPT = "Transcript"
    FACT = "fact"


@dataclass(frozen=True)
class EvidenceItem:
    """One Citation behind a Risk and its stance."""

    citation: Citation
    stance: Stance = Stance.CORROBORATES


@dataclass(frozen=True)
class EvidenceStrength:
    """How strong the evidence behind a Risk is, counted by code (never an LLM confidence).

    Attributes:
        independent_citations: Distinct Work Items, distinct facts and distinct Speaker IDs.
        source_types: The source types cited, in display order.
        corroborating: Independent sources that support the Risk.
        contradicting: Independent sources that speak against it (any contradicting item).
    """

    independent_citations: int
    source_types: tuple[EvidenceSourceType, ...]
    corroborating: int
    contradicting: int

    @property
    def conflicting(self) -> bool:
        """Whether some sources support the Risk and others speak against it."""
        return self.corroborating > 0 and self.contradicting > 0


def _source_of(citation: Citation) -> tuple[EvidenceSourceType, str]:
    """The independent source of a Citation: utterances count once per Speaker ID."""
    if isinstance(citation, WorkItemCitation):
        return EvidenceSourceType.WORK_ITEM, citation.work_item_id
    if isinstance(citation, UtteranceCitation):
        return EvidenceSourceType.TRANSCRIPT, citation.speaker_id
    if isinstance(citation, FactCitation):
        return EvidenceSourceType.FACT, citation.fact_id
    msg = f"unknown Citation kind {citation!r}"  # pragma: no cover - the union is closed
    raise TypeError(msg)  # pragma: no cover


def evidence_strength(items: Iterable[EvidenceItem]) -> EvidenceStrength:
    """Count the independent Citations, their source types and their stance.

    One independent source (a Work Item, a fact, or one Speaker ID across utterances) counts
    as contradicting when any of its items contradicts, and as corroborating otherwise.
    """
    stances: dict[tuple[EvidenceSourceType, str], Stance] = {}
    for item in items:
        source = _source_of(item.citation)
        if stances.get(source) is not Stance.CONTRADICTS:
            stances[source] = item.stance
    types = {source_type for source_type, _ in stances}
    contradicting = sum(1 for stance in stances.values() if stance is Stance.CONTRADICTS)
    return EvidenceStrength(
        independent_citations=len(stances),
        source_types=tuple(
            source_type for source_type in EvidenceSourceType if source_type in types
        ),
        corroborating=len(stances) - contradicting,
        contradicting=contradicting,
    )
