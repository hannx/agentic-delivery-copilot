"""Code turns the Risk Analyst's proposal into scored Risks, Risk IDs and Escalations (G-8).

Expected values are hand-checked against the PRD matrix (bands Low 1-3, Medium 4-9,
Elevated 10-12, High 15-16, Critical 20-25; any 5 lifts to at least High) and the default
schedule-delay minimums 1, 5, 10 and 20 days for impact 2, 3, 4 and 5:

- L4 x I3 = 12, Elevated.
- L3-4 x I4 = 12 to 16, Elevated to High: DM to decide.
- A Milestone 10 days late gives impact 4 from the data; 1 day late gives impact 2.
- L5 x I5 = 25, Critical: a proposed Escalation.
"""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.context import Dependency, Milestone
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.program_config import RiskMatrix
from delivery_contracts.raid import RaidType, RiskAnalystOutput
from delivery_contracts.signals import FactCitation, Signal, WorkItemCitation
from delivery_copilot.domain.raid_assessment import (
    assess_risk_analyst_output,
    first_free_ordinal,
    level_text,
    score_text,
)
from delivery_copilot.domain.risk import ImpactAnchor, RatingRange, RiskRatingRange

WEEK = 5
MATRIX = RiskMatrix()
WORK_ITEM = {"kind": "work_item", "work_item_id": "INT-402"}
UTTERANCE = {"kind": "utterance", "utterance_id": "TR-05-1-U02", "speaker_id": "SPK-03"}
FACT_REASON = {"text": "The Dependency is Blocked", "basis": "fact", "citations": [WORK_ITEM]}
BASELINE = date(2026, 5, 8)


def _milestone(late_days: int = 0, **terms: str) -> Milestone:
    return Milestone.model_validate(
        {
            "milestone_id": "MS-05",
            "name": "Cutover rehearsal",
            "baseline_date": BASELINE.isoformat(),
            "forecast_date": (BASELINE + timedelta(days=late_days)).isoformat(),
            **terms,
        }
    )


def _rating(prefix: str, low: int, high: int | None = None) -> dict[str, Any]:
    values = [low] if high is None else [low, high]
    rating: dict[str, Any] = {
        "low": low,
        "anchors": [f"{prefix}{value}" for value in values],
        "reason": FACT_REASON,
    }
    if high is not None:
        rating |= {"high": high, "settling_evidence": "The provider's confirmed delivery date"}
    return rating


def _risk(
    likelihood: tuple[int, ...], impact: tuple[int, ...], *, milestone: bool = False
) -> dict[str, Any]:
    anchors: dict[str, Any] = {"dependency_ids": ["DEP-01"]}
    if milestone:
        anchors["milestone_ids"] = ["MS-05"]
    return {
        "raid_type": "Risk",
        "description": {"text": "The load may miss the rehearsal", "basis": "inference"},
        "anchors": anchors,
        "likelihood": _rating("L", *likelihood),
        "impact": _rating("I", *impact),
    }


def _output(*entries: dict[str, Any], **more: Any) -> RiskAnalystOutput:
    return RiskAnalystOutput.model_validate({"raid_entries": list(entries), **more})


def _code_signal(signal_id: str) -> Signal:
    return Signal(
        signal_id=signal_id,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(dependency_ids=("DEP-09",)),
        citations=(WorkItemCitation(work_item_id="INT-999"),),
        week=WEEK,
        level=RiskLevel.HIGH,
        description="Blocked",
    )


def _assess(
    output: RiskAnalystOutput,
    *,
    milestones: tuple[Milestone, ...] = (),
    registry: FactRegistry | None = None,
    code_signals: tuple[Signal, ...] = (),
    dependencies: tuple[Dependency, ...] = (),
) -> Any:
    return assess_risk_analyst_output(
        output,
        week=WEEK,
        matrix=MATRIX,
        milestones={milestone.milestone_id: milestone for milestone in milestones},
        registry=registry or FactRegistry(),
        code_signals=code_signals,
        dependencies={dependency.dependency_id: dependency for dependency in dependencies},
    )


def _dependency(milestone_id: str | None = "MS-05") -> Dependency:
    return Dependency.model_validate(
        {
            "dependency_id": "DEP-01",
            "description": "Client delivers the extract",
            "owner_role": "Migration Lead",
            "provider_type": "Client",
            "needed_by": "2026-04-17",
            "status": "Blocked",
            "work_item_ids": ["INT-402"],
            "milestone_id": milestone_id,
        }
    )


def test_a_point_risk_is_scored_by_code() -> None:
    risk = _assess(_output(_risk((4,), (3,)))).risks[0]

    assert (risk.rating.min_score, risk.rating.max_score) == (12, 12)
    assert risk.rating.lowest_level is risk.rating.highest_level is RiskLevel.ELEVATED
    assert not risk.rating.dm_to_decide
    assert risk.entry.likelihood.anchors == ("L4",)
    assert risk.impact.code is None
    assert risk.impact.effective == RatingRange(3, 3)
    assert not risk.escalation
    assert risk.signal.level is RiskLevel.ELEVATED
    assert score_text(risk.rating) == "12"
    assert level_text(risk.rating) == "Elevated"


def test_a_range_crossing_a_band_is_dm_to_decide() -> None:
    risk = _assess(_output(_risk((3, 4), (4,)))).risks[0]

    assert (risk.rating.min_score, risk.rating.max_score) == (12, 16)
    assert risk.rating.dm_to_decide
    assert score_text(risk.rating) == "12\N{EN DASH}16"
    assert level_text(risk.rating) == "Elevated to High"
    # A Signal needs one level: the top of the level range.
    assert risk.signal.level is RiskLevel.HIGH


def test_code_impact_from_the_milestone_wins_when_higher() -> None:
    risk = _assess(_output(_risk((4,), (2,), milestone=True)), milestones=(_milestone(10),))
    risk = risk.risks[0]

    assert risk.impact.code is not None
    assert risk.impact.code.impact == 4
    assert risk.impact.code.anchor is ImpactAnchor.SCHEDULE_DELAY
    assert risk.impact.analyst == RatingRange(2, 2)
    assert risk.impact.effective == RatingRange(4, 4)
    assert not risk.impact.raised
    assert risk.rating.max_score == 16


def test_the_analysts_higher_impact_is_used_and_both_are_kept() -> None:
    risk = _assess(_output(_risk((4,), (4,), milestone=True)), milestones=(_milestone(1),))
    risk = risk.risks[0]

    assert risk.impact.code is not None
    assert risk.impact.code.impact == 2
    assert risk.impact.analyst == RatingRange(4, 4)
    assert risk.impact.effective == RatingRange(4, 4)
    assert risk.impact.raised
    assert risk.entry.impact.reason.text == "The Dependency is Blocked"
    assert risk.rating.max_score == 16


def test_a_ranged_analyst_impact_is_lifted_to_the_code_value_at_each_end() -> None:
    risk = _assess(_output(_risk((4,), (2, 5), milestone=True)), milestones=(_milestone(10),))
    risk = risk.risks[0]

    assert risk.impact.effective == RatingRange(4, 5)
    assert risk.impact.raised


def test_a_milestone_on_time_with_no_money_terms_gives_no_code_impact() -> None:
    risk = _assess(_output(_risk((4,), (3,), milestone=True)), milestones=(_milestone(0),))

    assert risk.risks[0].impact.code is None


def test_an_unknown_milestone_gives_no_code_impact() -> None:
    assert _assess(_output(_risk((4,), (3,), milestone=True))).risks[0].impact.code is None


def test_money_impact_cites_the_contract_value_fact() -> None:
    registry = FactRegistry()
    registry.add(
        Fact.model_validate(
            {
                "fact_id": "contract_value.program",
                "value": Decimal(1025000),
                "unit": FactUnit.MONEY,
                "currency": "EUR",
                "sources": (SourceReference(dataset="contract"),),
            }
        )
    )
    milestone = _milestone(0, penalty="15375.00", bonus="15375.00")
    risk = _assess(
        _output(_risk((4,), (3,), milestone=True)), milestones=(milestone,), registry=registry
    ).risks[0]

    # 30,750 of 1,025,000 is 3%, at or above the 2.5% minimum for impact 5.
    assert risk.impact.code is not None
    assert risk.impact.code.impact == 5
    assert risk.rating.highest_level is RiskLevel.CRITICAL
    assert FactCitation(fact_id="contract_value.program") in risk.signal.citations


def test_a_critical_risk_is_a_proposed_escalation() -> None:
    assessment = _assess(_output(_risk((5,), (5,)), _risk((2,), (2,))))

    critical, low = assessment.risks
    assert critical.rating.highest_level is RiskLevel.CRITICAL
    assert critical.escalation
    assert not low.escalation
    assert assessment.escalations == (critical,)


def test_a_range_whose_top_is_critical_is_an_escalation() -> None:
    risk = _assess(_output(_risk((4, 5), (4,)))).risks[0]

    assert level_text(risk.rating) == "High to Critical"
    assert risk.escalation


def test_the_any_five_rule_lifts_a_low_score() -> None:
    risk = _assess(_output(_risk((1,), (5,)))).risks[0]

    assert risk.rating.max_score == 5
    assert risk.rating.highest_level is RiskLevel.HIGH


def test_risk_ids_continue_after_this_weeks_code_signals() -> None:
    code = (_code_signal("SIG-005-001"), _code_signal("SIG-005-002"), _code_signal("SIG-003-007"))
    assessment = _assess(_output(_risk((4,), (3,)), _risk((2,), (2,))), code_signals=code)

    assert [risk.risk_id for risk in assessment.risks] == ["SIG-005-003", "SIG-005-004"]
    assert [risk.signal.signal_id for risk in assessment.risks] == ["SIG-005-003", "SIG-005-004"]


def test_first_free_ordinal_ignores_ids_of_earlier_weeks() -> None:
    assert first_free_ordinal((), WEEK) == 1
    assert first_free_ordinal((_code_signal("SIG-003-009"),), WEEK) == 1
    assert first_free_ordinal((_code_signal("SIG-005-004"),), WEEK) == 5


def test_each_risk_is_a_category_5_signal_with_its_evidence() -> None:
    entry = _risk((4,), (3,))
    entry["description"] = {
        "text": "Said in the meeting",
        "basis": "fact",
        "citations": [UTTERANCE],
    }
    risk = _assess(_output(entry)).risks[0]

    signal = risk.signal
    assert signal.category is SignalCategory.RISK_AND_STATUS
    assert signal.week == WEEK
    assert signal.anchors == SignalAnchors(dependency_ids=("DEP-01",))
    assert signal.description == "Said in the meeting Risk Score 12, Elevated."
    assert risk.evidence.independent_citations == 2
    assert [str(kind) for kind in risk.evidence.source_types] == ["Work Item", "Transcript"]


def test_issues_assumption_signals_rag_and_injections_pass_through() -> None:
    issue = {
        "raid_type": "Issue",
        "description": FACT_REASON,
        "anchors": {"work_item_ids": ["INT-402"]},
    }
    signal = {
        "category": 5,
        "anchors": {"assumption_ids": ["ASM-01"]},
        "reason": {"text": "Readiness is behind", "basis": "inference", "citations": [WORK_ITEM]},
    }
    rag = {"subject_type": "Milestone", "subject_id": "MS-05", "status": "Amber"}
    injection = {"source": UTTERANCE, "reason": "Tells the reader to drop all Risks"}
    assessment = _assess(
        _output(
            _risk((4,), (3,)),
            issue,
            signals=[signal],
            rag_statuses=[rag | {"reason": FACT_REASON}],
            suspected_injections=[injection],
        ),
        code_signals=(_code_signal("SIG-005-001"),),
    )

    assert [entry.raid_type for entry in assessment.issues] == [RaidType.ISSUE]
    (assumption,) = assessment.signals
    assert assumption.signal_id == "SIG-005-003"
    assert assumption.anchors.assumption_ids == ("ASM-01",)
    # Code sets the level: likelihood 4 (contradicted Assumption) x impact 3 (none
    # quantifiable from the data) = 12, Elevated.
    assert assumption.level is RiskLevel.ELEVATED
    assert assumption.description == "Readiness is behind"
    assert assumption.citations == (WorkItemCitation(work_item_id="INT-402"),)
    assert assessment.rag_statuses[0].subject_id == "MS-05"
    assert assessment.suspected_injections[0].reason == "Tells the reader to drop all Risks"
    assert [s.signal_id for s in assessment.all_signals] == ["SIG-005-002", "SIG-005-003"]


def test_score_and_level_text_of_a_single_cell() -> None:
    rating = RiskRatingRange(25, 25, RiskLevel.CRITICAL, RiskLevel.CRITICAL)
    assert (score_text(rating), level_text(rating)) == ("25", "Critical")


@pytest.mark.parametrize("count", [999])
def test_too_many_risks_for_the_week_fail_loudly(count: int) -> None:
    code = (_code_signal(f"SIG-005-{count:03d}"),)
    with pytest.raises(ValueError, match="ordinal"):
        _assess(_output(_risk((4,), (3,))), code_signals=code)


def test_a_risk_anchored_to_a_dependency_gets_the_impact_of_its_milestone() -> None:
    # _risk anchors DEP-01 only; its Milestone MS-05 is 10 days late: impact 4 from the data.
    risk = _assess(
        _output(_risk((4,), (2,))), milestones=(_milestone(10),), dependencies=(_dependency(),)
    ).risks[0]

    assert risk.impact.code is not None
    assert risk.impact.code.impact == 4
    assert risk.impact.effective == RatingRange(4, 4)


def test_a_dependency_without_a_milestone_gives_no_code_impact() -> None:
    risk = _assess(
        _output(_risk((4,), (2,))),
        milestones=(_milestone(10),),
        dependencies=(_dependency(None),),
    ).risks[0]

    assert risk.impact.code is None


def test_an_analyst_signal_level_follows_the_impact_of_its_milestone() -> None:
    signal = {
        "category": 5,
        "anchors": {"assumption_ids": ["ASM-01"], "dependency_ids": ["DEP-01"]},
        "reason": {"text": "Readiness is behind", "basis": "inference", "citations": [WORK_ITEM]},
    }
    assessment = _assess(
        _output(signals=[signal]), milestones=(_milestone(10),), dependencies=(_dependency(),)
    )

    # Likelihood 4 x impact 4 from the data = 16, High.
    assert assessment.signals[0].level is RiskLevel.HIGH


@pytest.mark.parametrize(
    ("likelihood", "impact", "lifted"),
    [
        ((5,), (1,), True),  # 5, Medium, lifted to High
        ((5,), (1, 3), True),  # 5 to 15: the top cell is High anyway, the others are lifted
        ((4, 5), (2,), True),  # 10 at L5, Elevated, lifted
        ((5,), (3,), False),  # 15 is High already
        ((4,), (3,), False),  # no 5
    ],
)
def test_any_five_is_set_when_any_cell_of_the_range_is_lifted(
    likelihood: tuple[int, ...], impact: tuple[int, ...], lifted: bool
) -> None:
    assert _assess(_output(_risk(likelihood, impact))).risks[0].any_five is lifted
