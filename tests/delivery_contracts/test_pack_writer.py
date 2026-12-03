"""The Pack writer's two structured outputs: the core slides and the rest (Story 5.3)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.pack_writer import CoreNotes, PackCoreOutput, PackRestOutput, RestNotes

NOTE = ["Open with the conclusion, then the one ask."]


def _option(name: str) -> dict[str, Any]:
    return {
        "name": name,
        "cost": {"text": "No extra cost"},
        "timeline": {"text": "No change"},
        "risk": {"text": "Low"},
    }


def _decision() -> dict[str, Any]:
    return {
        "title": "A third rehearsal protects the go-live date",
        "question": {"text": "Approve a third rehearsal?"},
        "options": [_option("Approve"), _option("Decline")],
        "recommendation": {"text": "Approve"},
        "deadline": "[Decision deadline]",
        "cost_of_delay": {"text": "The rehearsal no longer fits"},
        "approval": "The SteerCo approves a third rehearsal",
    }


def _core_notes(details: int) -> dict[str, Any]:
    return {
        "cover": NOTE,
        "agenda": NOTE,
        "executive_summary": NOTE,
        "decisions": NOTE,
        "decision_details": [NOTE for _ in range(details)],
        "milestones": NOTE,
        "risks": NOTE,
        "change_requests": NOTE,
    }


def _core(decisions: int = 1, details: int = 1) -> dict[str, Any]:
    return {
        "executive_summary": {"title": "Go-live holds", "claims": [{"text": "On track"}]},
        "decisions_title": "One decision protects the cutover",
        "decisions": [_decision() for _ in range(decisions)],
        "milestones": {"title": "One Milestone is behind baseline"},
        "risks": {"title": "The vendor API is the top Risk"},
        "change_requests_title": "No change requests this period",
        "notes": _core_notes(details),
    }


def test_a_core_output_with_one_detail_note_per_decision_is_accepted() -> None:
    core = PackCoreOutput.model_validate(_core(decisions=2, details=2))
    assert len(core.decisions) == len(core.notes.decision_details) == 2


@pytest.mark.parametrize(("decisions", "details"), [(1, 0), (1, 2), (0, 1)])
def test_a_core_output_needs_exactly_one_detail_note_per_decision(
    decisions: int, details: int
) -> None:
    with pytest.raises(ValidationError, match="one detail note per decision"):
        PackCoreOutput.model_validate(_core(decisions, details))


@pytest.mark.parametrize("sentences", [[], NOTE * 4])
def test_notes_hold_one_to_three_sentences(sentences: list[str]) -> None:
    raw = _core_notes(0) | {"cover": sentences}
    with pytest.raises(ValidationError):
        CoreNotes.model_validate(raw)


def test_three_note_sentences_are_accepted() -> None:
    notes = CoreNotes.model_validate(_core_notes(0) | {"cover": NOTE * 3})
    assert len(notes.cover) == 3


def test_a_blank_note_sentence_is_refused() -> None:
    with pytest.raises(ValidationError):
        RestNotes.model_validate({"budget": ["  "], "actions": NOTE, "appendix": NOTE})


def test_the_rest_output_holds_budget_actions_appendix_and_their_notes() -> None:
    rest = PackRestOutput.model_validate(
        {
            "budget": {"title": "Contract value is [[fact:contract_value.total]]"},
            "actions_title": "Two actions close before the cutover",
            "next_period": [{"text": "Run the third rehearsal"}],
            "appendix": {"title": "Method and sources"},
            "notes": {"budget": NOTE, "actions": NOTE, "appendix": NOTE},
        }
    )
    assert rest.budget.rows == ()
    assert rest.next_period[0].text == "Run the third rehearsal"


@pytest.mark.parametrize("field", ["previous_actions", "benefits", "rag_status"])
def test_the_model_cannot_write_previous_actions_benefits_or_a_status(field: str) -> None:
    with pytest.raises(ValidationError):
        PackCoreOutput.model_validate(_core() | {field: []})
    rest = {
        "budget": {"title": "Budget"},
        "actions_title": "Actions",
        "appendix": {"title": "Appendix"},
        "notes": {"budget": NOTE, "actions": NOTE, "appendix": NOTE},
    }
    with pytest.raises(ValidationError):
        PackRestOutput.model_validate(rest | {field: []})
