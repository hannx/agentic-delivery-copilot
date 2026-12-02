"""The structured SteerCo Pack the Pack writer fills (Story 5.2/5.3, FR-18 to FR-20)."""

from __future__ import annotations

from datetime import date
from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.steerco_pack import (
    ChangeRequestKind,
    ChangeRequestRow,
    Decision,
    DecisionOption,
    PackClaim,
    PreviousAction,
    RiskRow,
    SteercoPack,
)

STATUS_WORDS = ("rag", "status", "score")
"""No pack field holds a RAG Status, Risk Score or CR status: code looks them up by ID."""


def _claim(text: str = "Testing is on track") -> dict[str, Any]:
    return {"text": text}


def _pack(**changes: Any) -> dict[str, Any]:
    pack: dict[str, Any] = {
        "executive_summary": {"title": "Summary", "claims": [], "rag_subject_ids": ["WS-INT"]},
        "decisions_title": "Two decisions are sought",
        "milestones": {"title": "Milestones hold", "rows": [], "so_what": []},
        "budget": {"title": "Budget holds", "rows": [], "so_what": []},
        "risks": {"title": "Risks are stable", "rows": [], "so_what": []},
        "change_requests_title": "One CR is proposed",
        "benefits": {"title": "Benefits are on track", "claims": []},
        "actions_title": "All actions are closed",
        "appendix": {"title": "Supporting detail", "claims": []},
    }
    pack.update(changes)
    return pack


def test_a_minimal_pack_validates_with_empty_lists() -> None:
    pack = SteercoPack.model_validate(_pack())
    assert pack.decisions == ()
    assert pack.change_requests == ()
    assert pack.previous_actions == ()


def test_a_claim_keeps_its_citations_in_order() -> None:
    claim = PackClaim.model_validate(
        {
            "text": "Rehearsal 2 slipped",
            "citations": [
                {"kind": "work_item", "work_item_id": "WI-142"},
                {"kind": "utterance", "utterance_id": "TR-07-3-U06", "speaker_id": "SPK-01"},
            ],
        }
    )
    assert [c.kind for c in claim.citations] == ["work_item", "utterance"]


def test_a_claim_citing_the_same_evidence_twice_is_refused() -> None:
    cite = {"kind": "work_item", "work_item_id": "WI-142"}
    with pytest.raises(ValidationError):
        PackClaim.model_validate({"text": "Slipped", "citations": [cite, cite]})


def test_unknown_fields_are_refused() -> None:
    with pytest.raises(ValidationError):
        SteercoPack.model_validate(_pack(rag_status="Green"))


def test_rag_subject_ids_are_unique() -> None:
    summary = {"title": "Summary", "claims": [], "rag_subject_ids": ["WS-INT", "WS-INT"]}
    with pytest.raises(ValidationError):
        SteercoPack.model_validate(_pack(executive_summary=summary))


def _option(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "cost": _claim("No extra cost"),
        "timeline": _claim("Two weeks"),
        "risk": _claim("Low"),
    }


def _decision(options: int) -> dict[str, Any]:
    return {
        "title": "Approve the extra test cycle",
        "question": _claim("Approve the extra cycle?"),
        "options": [_option(f"Option {chr(65 + i)}") for i in range(options)],
        "recommendation": _claim("Approve"),
        "deadline": "12 Dec 2026",
        "cost_of_delay": _claim("Go-live moves a week"),
        "approval": "The SteerCo approves the extra cycle",
    }


@pytest.mark.parametrize("options", [0, 1, 4])
def test_a_decision_needs_two_or_three_options(options: int) -> None:
    with pytest.raises(ValidationError):
        Decision.model_validate(_decision(options))


@pytest.mark.parametrize("options", [2, 3])
def test_a_decision_with_two_or_three_options_validates(options: int) -> None:
    decision = Decision.model_validate(_decision(options))
    assert len(decision.options) == options
    assert decision.deadline == "12 Dec 2026"
    assert decision.approval == "The SteerCo approves the extra cycle"


def test_a_decision_without_owner_has_none() -> None:
    assert Decision.model_validate(_decision(2)).owner is None


def test_an_option_states_cost_timeline_and_risk() -> None:
    option = DecisionOption.model_validate(_option("Approve"))
    assert (option.cost.text, option.timeline.text, option.risk.text) == (
        "No extra cost",
        "Two weeks",
        "Low",
    )


def test_a_risk_row_owner_and_ask_are_optional() -> None:
    row = RiskRow(risk_id="SIG-004-001", description=PackClaim(text="Vendor late"))
    assert (row.owner, row.ask) == (None, None)


def test_a_change_request_row_is_approved_or_a_candidate() -> None:
    row = ChangeRequestRow(
        change_request_id="SIG-005-002",
        kind=ChangeRequestKind.CANDIDATE,
        description=PackClaim(text="New export format"),
    )
    assert row.kind is ChangeRequestKind.CANDIDATE


def test_a_previous_action_has_a_due_date_and_done_flag() -> None:
    action = PreviousAction(description="Confirm the cutover window", due_date=date(2026, 11, 20))
    assert action.done is False
    assert action.owner is None


def _field_names(model: type[Any], seen: set[type[Any]]) -> set[str]:
    if model in seen:
        return set()
    seen.add(model)
    names: set[str] = set()
    for name, info in model.model_fields.items():
        names.add(name)
        for arg in _types(info.annotation):
            if isinstance(arg, type) and hasattr(arg, "model_fields"):
                names |= _field_names(arg, seen)
    return names


def _types(annotation: Any) -> list[Any]:
    found = [annotation]
    for arg in getattr(annotation, "__args__", ()):
        found.extend(_types(arg))
    for meta in getattr(annotation, "__metadata__", ()):
        found.append(meta)
    origin = getattr(annotation, "__origin__", None)
    if origin is not None:
        found.append(origin)
    return found


def test_no_field_holds_a_status_or_score() -> None:
    names = _field_names(SteercoPack, set())
    assert "rag_subject_ids" in names
    offending = {
        name
        for name in names
        if any(word in name for word in STATUS_WORDS) and name != "rag_subject_ids"
    }
    assert offending == set()
