"""Signal contract: what an Analyst proposes and what a numbered Signal holds (FR-11, AD-6)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import TypeAdapter, ValidationError

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.signals import (
    FactCitation,
    FactId,
    Signal,
    SignalId,
    SignalProposal,
    UtteranceCitation,
    WorkItemCitation,
)

PROPOSAL_FIELDS = {"category", "anchors", "citations", "week", "level", "description"}


def _proposal(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "category": 5,
        "anchors": {"work_item_ids": ["INT-402"], "workstream_ids": ["WS-INT"]},
        "citations": [{"kind": "work_item", "work_item_id": "INT-402"}],
        "week": 3,
        "level": "High",
        "description": "Interface build slips past its due date",
    }
    return record | overrides


def test_valid_proposal_keeps_every_field() -> None:
    proposal = SignalProposal.model_validate(_proposal())

    assert proposal.category is SignalCategory.RISK_AND_STATUS
    assert proposal.anchors == SignalAnchors(work_item_ids=("INT-402",), workstream_ids=("WS-INT",))
    assert proposal.citations == (WorkItemCitation(work_item_id="INT-402"),)
    assert proposal.week == 3
    assert proposal.level is RiskLevel.HIGH
    assert proposal.description == "Interface build slips past its due date"


def test_proposal_has_exactly_the_agent_facing_fields() -> None:
    assert set(SignalProposal.model_fields) == PROPOSAL_FIELDS


def test_signal_is_proposal_fields_plus_signal_id() -> None:
    assert set(Signal.model_fields) == PROPOSAL_FIELDS | {"signal_id"}
    assert Signal.model_fields["signal_id"].is_required()


@pytest.mark.parametrize("category", [0, 8, -1])
def test_category_outside_one_to_seven_is_rejected(category: int) -> None:
    with pytest.raises(ValidationError, match="Input should be 1, 2, 3, 4, 5, 6 or 7"):
        SignalProposal.model_validate(_proposal(category=category))


@pytest.mark.parametrize("category", range(1, 8))
def test_every_category_one_to_seven_is_accepted(category: int) -> None:
    assert SignalProposal.model_validate(_proposal(category=category)).category == category


def test_proposal_without_citation_is_rejected() -> None:
    with pytest.raises(ValidationError, match="citations"):
        SignalProposal.model_validate(_proposal(citations=()))


def test_proposal_without_anchor_is_rejected() -> None:
    with pytest.raises(ValidationError, match="at least one anchor"):
        SignalProposal.model_validate(_proposal(anchors={}))


@pytest.mark.parametrize(
    ("extra_field", "value"),
    [("signal_id", "SIG-003-001"), ("person_ids", ["P-01"]), ("owner_id", "P-01")],
)
def test_proposal_rejects_agent_supplied_extra_field(extra_field: str, value: object) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SignalProposal.model_validate(_proposal(**{extra_field: value}))


def test_anchors_reject_person_ids() -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        SignalProposal.model_validate(
            _proposal(anchors={"work_item_ids": ["INT-402"], "person_ids": ["P-01"]})
        )


@pytest.mark.parametrize(
    "model",
    [SignalProposal, Signal, SignalAnchors, WorkItemCitation, UtteranceCitation, FactCitation],
)
def test_no_person_or_owner_field_exists(model: type[Any]) -> None:
    names = set(model.model_fields)
    assert not {name for name in names if "person" in name or "owner" in name}


def test_speaker_id_appears_only_inside_an_utterance_citation() -> None:
    assert "speaker_id" in UtteranceCitation.model_fields
    for model in (SignalProposal, Signal, SignalAnchors, WorkItemCitation, FactCitation):
        assert "speaker_id" not in model.model_fields


def test_each_citation_kind_is_parsed_into_its_model() -> None:
    proposal = SignalProposal.model_validate(
        _proposal(
            citations=[
                {"kind": "work_item", "work_item_id": "INT-402"},
                {"kind": "utterance", "utterance_id": "U-0101", "speaker_id": "SPK-03"},
                {"kind": "fact", "fact_id": "finance.margin_vs_plan"},
            ]
        )
    )

    assert proposal.citations == (
        WorkItemCitation(work_item_id="INT-402"),
        UtteranceCitation(utterance_id="U-0101", speaker_id="SPK-03"),
        FactCitation(fact_id="finance.margin_vs_plan"),
    )


@pytest.mark.parametrize(
    "citation",
    [
        {"kind": "meeting", "meeting_id": "M-1"},
        {"work_item_id": "INT-402"},
        {"kind": "utterance", "utterance_id": "U-0101"},
        {"kind": "work_item", "utterance_id": "U-0101", "speaker_id": "SPK-03"},
        {"kind": "work_item", "work_item_id": "INT-402", "speaker_id": "SPK-03"},
        {"kind": "work_item", "work_item_id": " INT-402"},
    ],
)
def test_malformed_citation_is_rejected(citation: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        SignalProposal.model_validate(_proposal(citations=[citation]))


@pytest.mark.parametrize(
    "fact_id", ["finance.margin_vs_plan", "evm.cpi", "schedule.milestone.slip_days"]
)
def test_fact_id_accepts_dotted_lowercase(fact_id: str) -> None:
    assert TypeAdapter(FactId).validate_python(fact_id) == fact_id


@pytest.mark.parametrize(
    "fact_id",
    [
        "Margin",
        "margin",
        "Finance.margin",
        "finance.",
        ".margin",
        "finance..margin",
        "fin ance.x",
        "",
    ],
)
def test_fact_id_rejects_other_forms(fact_id: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(FactId).validate_python(fact_id)


@pytest.mark.parametrize("signal_id", ["SIG-003-001", "SIG-001-999", "SIG-999-010"])
def test_signal_id_accepts_week_and_ordinal_form(signal_id: str) -> None:
    assert TypeAdapter(SignalId).validate_python(signal_id) == signal_id


@pytest.mark.parametrize(
    "signal_id",
    ["SIG-3-1", "SIG-003-0001", "sig-003-001", "SIG-000-001", "SIG-003-000", "SIG003001", ""],
)
def test_signal_id_rejects_other_forms(signal_id: str) -> None:
    with pytest.raises(ValidationError):
        TypeAdapter(SignalId).validate_python(signal_id)


def test_signal_requires_a_valid_signal_id() -> None:
    signal = Signal.model_validate(_proposal(signal_id="SIG-003-001"))
    assert signal.signal_id == "SIG-003-001"
    with pytest.raises(ValidationError, match="signal_id"):
        Signal.model_validate(_proposal())
    with pytest.raises(ValidationError, match="signal_id"):
        Signal.model_validate(_proposal(signal_id="SIG-3-1"))


@pytest.mark.parametrize(
    ("week", "message"),
    [
        (0, "greater than or equal to 1"),
        (True, "valid integer"),
        (2.0, "valid integer"),
        ("3", "valid integer"),
    ],
)
def test_week_must_be_a_program_week(week: object, message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        SignalProposal.model_validate(_proposal(week=week))


@pytest.mark.parametrize("level", ["Severe", "", "high"])
def test_level_must_be_a_risk_level(level: str) -> None:
    with pytest.raises(ValidationError, match="Input should be 'Low', 'Medium'"):
        SignalProposal.model_validate(_proposal(level=level))


def test_description_must_not_be_blank() -> None:
    with pytest.raises(ValidationError, match="String should match pattern"):
        SignalProposal.model_validate(_proposal(description="   "))


def test_proposal_is_immutable() -> None:
    proposal = SignalProposal.model_validate(_proposal())
    with pytest.raises(ValidationError):
        proposal.week = 4  # type: ignore[misc]  # frozen model: assignment must fail at runtime


def test_repeated_citation_is_rejected() -> None:
    citation = {"kind": "work_item", "work_item_id": "INT-402"}
    with pytest.raises(ValidationError, match="citations must be unique"):
        SignalProposal.model_validate(_proposal(citations=[citation, citation]))


def test_distinct_citations_of_one_record_kind_are_accepted() -> None:
    proposal = SignalProposal.model_validate(
        _proposal(
            citations=[
                {"kind": "work_item", "work_item_id": "INT-402"},
                {"kind": "work_item", "work_item_id": "INT-403"},
            ]
        )
    )
    assert len(proposal.citations) == 2
