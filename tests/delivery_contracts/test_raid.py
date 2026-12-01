"""The Risk Analyst's output: RAID entries with anchored ratings and RAG proposals (FR-12)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.analyst_output import AnalystOutput, Basis
from delivery_contracts.answer_key import RagStatus, RagSubjectType
from delivery_contracts.raid import (
    ImpactRating,
    LikelihoodRating,
    RagStatusProposal,
    RaidEntryProposal,
    RaidType,
    RiskAnalystOutput,
)
from delivery_contracts.signals import WorkItemCitation

WORK_ITEM = {"kind": "work_item", "work_item_id": "INT-402"}
REASON = {"text": "The Dependency is Blocked", "basis": "fact", "citations": [WORK_ITEM]}


def _rating(**overrides: Any) -> dict[str, Any]:
    return {"low": 4, "anchors": ["L4"], "reason": REASON} | overrides


def test_a_point_rating_names_the_anchor_of_its_value() -> None:
    rating = LikelihoodRating.model_validate(_rating())

    assert (rating.low, rating.top) == (4, 4)
    assert rating.anchors == ("L4",)
    assert not rating.is_range


def test_a_range_names_one_anchor_per_end_and_the_evidence_that_settles_it() -> None:
    rating = ImpactRating.model_validate(
        {
            "low": 3,
            "high": 4,
            "anchors": ["I3", "I4"],
            "reason": REASON,
            "settling_evidence": "The revised forecast date of the Milestone",
        }
    )

    assert rating.is_range
    assert (rating.low, rating.top) == (3, 4)


def test_a_range_without_settling_evidence_is_invalid() -> None:
    with pytest.raises(ValidationError, match="a range needs the evidence that would settle it"):
        LikelihoodRating.model_validate(_rating(low=3, high=4, anchors=["L3", "L4"]))


def test_settling_evidence_on_a_point_rating_is_refused() -> None:
    with pytest.raises(ValidationError, match="only a range takes settling evidence"):
        LikelihoodRating.model_validate(_rating(settling_evidence="More data"))


def test_an_anchor_for_another_value_is_invalid() -> None:
    with pytest.raises(ValidationError, match="anchors must be exactly L4"):
        LikelihoodRating.model_validate(_rating(anchors=["L3"]))


def test_a_missing_end_anchor_is_invalid() -> None:
    with pytest.raises(ValidationError, match="anchors must be exactly L3, L4"):
        LikelihoodRating.model_validate(
            _rating(low=3, high=4, anchors=["L3"], settling_evidence="x")
        )


def test_an_impact_anchor_on_a_likelihood_is_invalid() -> None:
    with pytest.raises(ValidationError):
        LikelihoodRating.model_validate(_rating(anchors=["I4"]))


def test_a_range_low_above_high_is_invalid() -> None:
    with pytest.raises(ValidationError, match="low must not be above high"):
        ImpactRating.model_validate(
            {
                "low": 4,
                "high": 3,
                "anchors": ["I3", "I4"],
                "reason": REASON,
                "settling_evidence": "x",
            }
        )


@pytest.mark.parametrize("value", [0, 6, "4", 4.0, True])
def test_a_rating_is_an_integer_from_one_to_five(value: object) -> None:
    with pytest.raises(ValidationError):
        LikelihoodRating.model_validate(_rating(low=value))


def _risk(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "raid_type": "Risk",
        "description": {"text": "The Milestone may slip", "basis": "inference"},
        "anchors": {"dependency_ids": ["DEP-01"], "milestone_ids": ["MS-05"]},
        "likelihood": _rating(),
        "impact": {"low": 3, "anchors": ["I3"], "reason": REASON},
    }
    return record | overrides


def test_a_risk_has_a_description_anchors_and_both_ratings() -> None:
    entry = RaidEntryProposal.model_validate(_risk())

    assert entry.raid_type is RaidType.RISK
    assert entry.description.basis is Basis.INFERENCE
    assert entry.likelihood is not None
    assert entry.impact is not None
    # Every Statement's Citations, each once, in order.
    assert entry.citations == (WorkItemCitation(work_item_id="INT-402"),)


@pytest.mark.parametrize("missing", ["likelihood", "impact"])
def test_a_risk_without_a_rating_is_invalid(missing: str) -> None:
    with pytest.raises(ValidationError, match="a Risk needs a likelihood and an impact"):
        RaidEntryProposal.model_validate(_risk(**{missing: None}))


def test_a_risk_without_any_citation_is_invalid() -> None:
    reason = {"text": "Seems likely", "basis": "hypothesis"}
    with pytest.raises(ValidationError, match="a Risk needs at least one Citation"):
        RaidEntryProposal.model_validate(
            _risk(
                likelihood={"low": 2, "anchors": ["L2"], "reason": reason},
                impact={"low": 2, "anchors": ["I2"], "reason": reason},
            )
        )


def test_an_issue_takes_no_rating() -> None:
    issue = RaidEntryProposal.model_validate(
        _risk(
            raid_type="Issue",
            description=REASON,
            likelihood=None,
            impact=None,
        )
    )

    assert issue.raid_type is RaidType.ISSUE
    with pytest.raises(ValidationError, match="an Issue takes no likelihood or impact"):
        RaidEntryProposal.model_validate(_risk(raid_type="Issue", description=REASON))


def test_an_issue_needs_a_citation() -> None:
    with pytest.raises(ValidationError, match="an Issue needs at least one Citation"):
        RaidEntryProposal.model_validate(
            _risk(
                raid_type="Issue",
                description={"text": "x", "basis": "hypothesis"},
                likelihood=None,
                impact=None,
            )
        )


def test_a_rag_proposal_has_a_subject_status_and_reason() -> None:
    rag = RagStatusProposal.model_validate(
        {"subject_type": "Milestone", "subject_id": "MS-05", "status": "Amber", "reason": REASON}
    )

    assert rag.subject_type is RagSubjectType.MILESTONE
    assert rag.status is RagStatus.AMBER


def _signal(category: int) -> dict[str, Any]:
    return {
        "category": category,
        "anchors": {"assumption_ids": ["ASM-01"]},
        "reason": REASON,
    }


def test_the_risk_analyst_output_is_an_analyst_output() -> None:
    output = RiskAnalystOutput.model_validate({"raid_entries": [_risk()], "signals": [_signal(5)]})

    assert isinstance(output, AnalystOutput)
    assert len(output.raid_entries) == 1
    assert output.rag_statuses == ()


def test_risk_analyst_signals_must_be_category_5() -> None:
    with pytest.raises(ValidationError, match="Risk Analyst Signals must be category 5"):
        RiskAnalystOutput.model_validate({"signals": [_signal(3)]})


def test_one_rag_status_per_subject() -> None:
    rag = {"subject_type": "Workstream", "subject_id": "WS-INT", "status": "Red", "reason": REASON}
    with pytest.raises(ValidationError, match="one RAG Status per subject"):
        RiskAnalystOutput.model_validate({"rag_statuses": [rag, rag | {"status": "Amber"}]})


def test_a_risk_description_stated_as_fact_without_a_citation_is_invalid_output() -> None:
    # What the model returns as JSON; the SDK adapter validates it with this schema.
    raw = {
        "raid_entries": [
            _risk(description={"text": "The extract is Blocked", "basis": "fact", "citations": []})
        ]
    }
    with pytest.raises(ValidationError, match="a fact needs at least one Citation"):
        RiskAnalystOutput.model_validate(raw)
