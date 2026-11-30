"""Risk matrix banding, impact anchors and evidence strength (FR-12, G-8).

Expected values are hand-checked from the PRD risk matrix (1-3 Low, 4-9 Medium, 10-12
Elevated, 15-16 High, 20-25 Critical; any 5 is at least High) and the PRD default impact
thresholds, never taken from running the code.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.answer_key import RiskLevel
from delivery_contracts.program_config import ImpactAnchors, RiskBand, RiskMatrix
from delivery_contracts.signals import FactCitation, UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.risk import (
    EvidenceItem,
    EvidenceSourceType,
    ImpactAnchor,
    ImpactConsequence,
    RatingRange,
    Stance,
    assess_impact,
    evidence_strength,
    score_risk,
    score_risk_range,
)

LOW, MEDIUM, ELEVATED, HIGH, CRITICAL = (
    RiskLevel.LOW,
    RiskLevel.MEDIUM,
    RiskLevel.ELEVATED,
    RiskLevel.HIGH,
    RiskLevel.CRITICAL,
)
MATRIX = RiskMatrix()
ANCHORS = ImpactAnchors()

# (likelihood, impact, score, level, any-5 lifted the level)
CELLS = [
    (1, 1, 1, LOW, False),
    (1, 2, 2, LOW, False),
    (1, 3, 3, LOW, False),
    (1, 4, 4, MEDIUM, False),
    (1, 5, 5, HIGH, True),
    (2, 1, 2, LOW, False),
    (2, 2, 4, MEDIUM, False),
    (2, 3, 6, MEDIUM, False),
    (2, 4, 8, MEDIUM, False),
    (2, 5, 10, HIGH, True),
    (3, 1, 3, LOW, False),
    (3, 2, 6, MEDIUM, False),
    (3, 3, 9, MEDIUM, False),
    (3, 4, 12, ELEVATED, False),
    (3, 5, 15, HIGH, False),
    (4, 1, 4, MEDIUM, False),
    (4, 2, 8, MEDIUM, False),
    (4, 3, 12, ELEVATED, False),
    (4, 4, 16, HIGH, False),
    (4, 5, 20, CRITICAL, False),
    (5, 1, 5, HIGH, True),
    (5, 2, 10, HIGH, True),
    (5, 3, 15, HIGH, False),
    (5, 4, 20, CRITICAL, False),
    (5, 5, 25, CRITICAL, False),
]


def test_the_table_covers_all_25_cells() -> None:
    assert {(cell[0], cell[1]) for cell in CELLS} == {
        (likelihood, impact) for likelihood in range(1, 6) for impact in range(1, 6)
    }


@pytest.mark.parametrize(("likelihood", "impact", "score", "level", "lifted"), CELLS)
def test_each_cell_gets_the_prd_score_and_band(
    likelihood: int, impact: int, score: int, level: RiskLevel, lifted: bool
) -> None:
    rated = score_risk(likelihood, impact, MATRIX)
    assert (rated.likelihood, rated.impact) == (likelihood, impact)
    assert rated.score == score
    assert rated.level is level
    assert rated.any_five_applied is lifted


@pytest.mark.parametrize(("likelihood", "impact"), [(0, 3), (6, 3), (3, 0), (3, 6)])
def test_a_point_outside_one_to_five_is_refused(likelihood: int, impact: int) -> None:
    with pytest.raises(ValueError, match="1 to 5"):
        score_risk(likelihood, impact, MATRIX)


def test_bands_and_the_any_five_floor_come_from_the_config() -> None:
    matrix = RiskMatrix(
        bands=(
            RiskBand(level=LOW, min_score=1, max_score=9),
            RiskBand(level=HIGH, min_score=10, max_score=25),
        ),
        any_five_minimum_level=LOW,
    )
    assert score_risk(3, 3, matrix).level is LOW
    assert score_risk(2, 5, matrix).level is HIGH
    lifted = RiskMatrix(any_five_minimum_level=CRITICAL)
    assert score_risk(5, 1, lifted).level is CRITICAL
    assert score_risk(5, 1, lifted).any_five_applied


@pytest.mark.parametrize(
    ("likelihood", "impact", "scores", "levels", "dm_to_decide"),
    [
        pytest.param(RatingRange(1, 2), 1, (1, 2), (LOW, LOW), False, id="inside-a-band"),
        pytest.param(RatingRange(3, 4), 4, (12, 16), (ELEVATED, HIGH), True, id="across-bands"),
        pytest.param(RatingRange(4, 5), 1, (4, 5), (MEDIUM, HIGH), True, id="any-five-corner"),
        pytest.param(3, RatingRange(3, 3), (9, 9), (MEDIUM, MEDIUM), False, id="one-cell"),
        pytest.param(
            RatingRange(2, 3), RatingRange(2, 3), (4, 9), (MEDIUM, MEDIUM), False, id="square"
        ),
    ],
)
def test_a_range_gives_score_and_level_ranges(
    likelihood: RatingRange | int,
    impact: RatingRange | int,
    scores: tuple[int, int],
    levels: tuple[RiskLevel, RiskLevel],
    dm_to_decide: bool,
) -> None:
    rated = score_risk_range(likelihood, impact, MATRIX)
    assert (rated.min_score, rated.max_score) == scores
    assert (rated.lowest_level, rated.highest_level) == levels
    assert rated.dm_to_decide is dm_to_decide


def test_a_range_whose_low_end_is_above_its_high_end_is_refused() -> None:
    with pytest.raises(ValueError, match="low"):
        RatingRange(4, 3)


@pytest.mark.parametrize(("low", "high"), [(0, 2), (4, 6)])
def test_a_range_outside_one_to_five_is_refused(low: int, high: int) -> None:
    with pytest.raises(ValueError, match="1 to 5"):
        RatingRange(low, high)


@pytest.mark.parametrize(
    ("days", "impact"),
    [(-3, 1), (0, 1), (1, 2), (4, 2), (5, 3), (9, 3), (10, 4), (14, 4), (19, 4), (20, 5)],
)
def test_schedule_delay_impact_uses_the_day_thresholds(days: int, impact: int) -> None:
    assessed = assess_impact(ImpactConsequence(schedule_delay_days=days), ANCHORS)
    assert assessed is not None
    assert assessed.impact == impact
    assert assessed.anchor is ImpactAnchor.SCHEDULE_DELAY


def test_cost_exposure_of_five_percent_of_budget_is_impact_4() -> None:
    consequence = ImpactConsequence(
        cost_exposure=Decimal("11000"), workstream_budget=Decimal("220000")
    )
    assessed = assess_impact(consequence, ANCHORS)
    assert assessed is not None
    assert (assessed.impact, assessed.anchor) == (4, ImpactAnchor.COST_EXPOSURE)
    assert assessed.share == Decimal("0.05")


def test_milestone_money_of_three_percent_of_contract_is_impact_5() -> None:
    consequence = ImpactConsequence(
        money_at_stake=Decimal("30750"), contract_value=Decimal("1025000")
    )
    assessed = assess_impact(consequence, ANCHORS)
    assert assessed is not None
    assert (assessed.impact, assessed.anchor) == (5, ImpactAnchor.MILESTONE_MONEY)
    assert assessed.share == Decimal("0.03")


@pytest.mark.parametrize(
    "consequence",
    [
        pytest.param(ImpactConsequence(), id="nothing"),
        pytest.param(
            ImpactConsequence(cost_exposure=Decimal(100), workstream_budget=Decimal(0)),
            id="budget-zero",
        ),
        pytest.param(ImpactConsequence(cost_exposure=Decimal(100)), id="no-budget"),
        pytest.param(
            ImpactConsequence(money_at_stake=Decimal(100), contract_value=Decimal(0)),
            id="contract-zero",
        ),
        pytest.param(ImpactConsequence(contract_value=Decimal(1000)), id="no-money"),
    ],
)
def test_nothing_quantifiable_gives_no_impact(consequence: ImpactConsequence) -> None:
    assert assess_impact(consequence, ANCHORS) is None


def test_the_highest_impact_wins() -> None:
    consequence = ImpactConsequence(
        schedule_delay_days=7, money_at_stake=Decimal("30750"), contract_value=Decimal("1025000")
    )
    assessed = assess_impact(consequence, ANCHORS)
    assert assessed is not None
    assert (assessed.impact, assessed.anchor) == (5, ImpactAnchor.MILESTONE_MONEY)


def test_a_tie_goes_to_schedule_then_cost_then_money() -> None:
    consequence = ImpactConsequence(
        schedule_delay_days=10,
        cost_exposure=Decimal("5"),
        workstream_budget=Decimal("100"),
        money_at_stake=Decimal("1"),
        contract_value=Decimal("100"),
    )
    assessed = assess_impact(consequence, ANCHORS)
    assert assessed is not None
    assert (assessed.impact, assessed.anchor) == (4, ImpactAnchor.SCHEDULE_DELAY)
    no_schedule = ImpactConsequence(
        cost_exposure=Decimal("5"),
        workstream_budget=Decimal("100"),
        money_at_stake=Decimal("1"),
        contract_value=Decimal("100"),
    )
    assessed = assess_impact(no_schedule, ANCHORS)
    assert assessed is not None
    assert assessed.anchor is ImpactAnchor.COST_EXPOSURE


def test_impact_thresholds_come_from_the_config() -> None:
    anchors = ImpactAnchors(schedule_delay_days=(Decimal(2), Decimal(4), Decimal(6), Decimal(8)))
    assessed = assess_impact(ImpactConsequence(schedule_delay_days=6), anchors)
    assert assessed is not None
    assert assessed.impact == 4


def test_evidence_strength_counts_independent_citations_types_and_stance() -> None:
    items = (
        EvidenceItem(WorkItemCitation(work_item_id="INT-819")),
        EvidenceItem(WorkItemCitation(work_item_id="INT-820")),
        EvidenceItem(UtteranceCitation(utterance_id="TR-01-1-U01", speaker_id="SPK-01")),
        EvidenceItem(
            UtteranceCitation(utterance_id="TR-01-1-U02", speaker_id="SPK-01"),
            Stance.CONTRADICTS,
        ),
        EvidenceItem(FactCitation(fact_id="contract_value.program")),
    )
    strength = evidence_strength(items)
    assert strength.independent_citations == 4
    assert set(strength.source_types) == {
        EvidenceSourceType.WORK_ITEM,
        EvidenceSourceType.TRANSCRIPT,
        EvidenceSourceType.FACT,
    }
    assert strength.corroborating == 3
    assert strength.contradicting == 1
    assert strength.conflicting is True


def test_the_same_work_item_or_fact_cited_twice_counts_once() -> None:
    items = (
        EvidenceItem(WorkItemCitation(work_item_id="INT-819")),
        EvidenceItem(WorkItemCitation(work_item_id="INT-819")),
        EvidenceItem(FactCitation(fact_id="contract_value.program")),
        EvidenceItem(FactCitation(fact_id="contract_value.program")),
    )
    strength = evidence_strength(items)
    assert strength.independent_citations == 2
    assert strength.source_types == (EvidenceSourceType.WORK_ITEM, EvidenceSourceType.FACT)
    assert (strength.corroborating, strength.contradicting) == (2, 0)
    assert strength.conflicting is False


def test_no_evidence_has_zero_strength() -> None:
    strength = evidence_strength(())
    assert strength.independent_citations == 0
    assert strength.source_types == ()
    assert (strength.corroborating, strength.contradicting) == (0, 0)
    assert strength.conflicting is False


def test_a_speaker_who_contradicts_once_stays_contradicting() -> None:
    items = (
        EvidenceItem(
            UtteranceCitation(utterance_id="TR-01-1-U01", speaker_id="SPK-01"),
            Stance.CONTRADICTS,
        ),
        EvidenceItem(UtteranceCitation(utterance_id="TR-01-1-U02", speaker_id="SPK-01")),
    )
    strength = evidence_strength(items)
    assert strength.independent_citations == 1
    assert (strength.corroborating, strength.contradicting) == (0, 1)
    assert strength.conflicting is False
