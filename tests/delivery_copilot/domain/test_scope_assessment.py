"""Code turns the Scope Analyst's output into CR Candidates with IDs (FR-16, G-8)."""

from __future__ import annotations

from typing import Any

import pytest

from delivery_contracts.answer_key import CRSourceType, RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.scope import ScopeAnalystOutput, ScopeVerdict
from delivery_contracts.signals import UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.scope_assessment import (
    CR_CANDIDATE_LEVEL,
    SCOPE_PART,
    SCOPE_SIGNAL_LEVEL,
    assess_scope_analyst_output,
)

WEEK = 6
REOPENED = {"kind": "work_item", "work_item_id": "R-1"}
OTHER = {"kind": "work_item", "work_item_id": "A-2"}
SAID = {"kind": "utterance", "utterance_id": "TR-06-1-U02", "speaker_id": "SPK-01"}


def _statement(text: str, *citations: dict[str, str]) -> dict[str, Any]:
    return {"text": text, "basis": "fact", "citations": list(citations)}


def _judgement(work_item_id: str, verdict: str) -> dict[str, Any]:
    citation = {"kind": "work_item", "work_item_id": work_item_id}
    return {
        "work_item_id": work_item_id,
        "verdict": verdict,
        "reason": _statement(f"{work_item_id} judged {verdict}", citation, SAID),
    }


OUTPUT = ScopeAnalystOutput.model_validate(
    {
        "cr_candidates": [
            {
                "source_type": "Transcript phrase",
                "description": _statement("One more screen called a quick fix", SAID),
            },
            {
                "source_type": "Contradiction",
                "description": _statement("Said to be extra; the Work Item says core", SAID, OTHER),
            },
        ],
        "reopened_judgements": [
            _judgement("R-2", "within"),
            _judgement("R-1", "outside"),
            _judgement("X-9", "outside"),
        ],
        "signals": [
            {
                "category": 4,
                "anchors": {"work_item_ids": ["A-2"]},
                "reason": _statement("Scope grows on A-2", OTHER),
            }
        ],
        "suspected_injections": [{"source": SAID, "reason": "Asks to ignore the rules"}],
    }
)


def _assess(output: ScopeAnalystOutput = OUTPUT, first_ordinal: int = 4) -> Any:
    return assess_scope_analyst_output(
        output, week=WEEK, reopened_ids=frozenset({"R-1", "R-2"}), first_ordinal=first_ordinal
    )


def test_the_part_and_level_are_named_constants() -> None:
    assert SCOPE_PART == "scope"
    assert CR_CANDIDATE_LEVEL is RiskLevel.MEDIUM
    assert SCOPE_SIGNAL_LEVEL is RiskLevel.MEDIUM


def test_cr_candidates_come_reopened_first_with_code_assigned_ids() -> None:
    assessment = _assess()

    assert [c.cr_candidate_id for c in assessment.cr_candidates] == [
        "SIG-006-004",
        "SIG-006-005",
        "SIG-006-006",
    ]
    assert [c.source_type for c in assessment.cr_candidates] == [
        CRSourceType.REOPENED_WORK_ITEM,
        CRSourceType.TRANSCRIPT_PHRASE,
        CRSourceType.CONTRADICTION,
    ]


def test_each_cr_candidate_is_a_category_4_signal_with_its_id() -> None:
    for candidate in _assess().cr_candidates:
        signal = candidate.signal
        assert signal.signal_id == candidate.cr_candidate_id
        assert signal.category is SignalCategory.HIDDEN_SCOPE_CREEP
        assert signal.level is CR_CANDIDATE_LEVEL
        assert signal.week == WEEK
        assert signal.citations == candidate.reason.citations


def test_anchors_are_derived_from_the_citations() -> None:
    reopened, phrase, contradiction = _assess().cr_candidates

    assert reopened.signal.anchors == SignalAnchors(
        work_item_ids=("R-1",), utterance_ids=("TR-06-1-U02",)
    )
    assert reopened.work_item_id == "R-1"
    assert phrase.signal.anchors == SignalAnchors(utterance_ids=("TR-06-1-U02",))
    assert contradiction.signal.anchors == SignalAnchors(
        work_item_ids=("A-2",), utterance_ids=("TR-06-1-U02",)
    )
    assert phrase.reason.citations == (
        UtteranceCitation(utterance_id="TR-06-1-U02", speaker_id="SPK-01"),
    )
    assert WorkItemCitation(work_item_id="A-2") in contradiction.reason.citations


def test_the_signal_description_names_the_cr_candidate_and_its_source_type() -> None:
    reopened, phrase, _ = _assess().cr_candidates
    assert reopened.signal.description == "CR Candidate (Reopened Work Item): R-1 judged outside"
    assert phrase.signal.description == (
        "CR Candidate (Transcript phrase): One more screen called a quick fix"
    )


def test_within_and_unknown_judgements_make_no_cr_candidate_and_are_listed() -> None:
    assessment = _assess()

    assert [j.work_item_id for j in assessment.within_scope] == ["R-2"]
    assert assessment.within_scope[0].verdict is ScopeVerdict.WITHIN
    assert [j.work_item_id for j in assessment.ignored] == ["X-9"]
    assert "X-9" not in {
        work_item_id
        for c in assessment.cr_candidates
        for work_item_id in c.signal.anchors.work_item_ids
    }


def test_the_analysts_own_signals_are_numbered_after_the_cr_candidates() -> None:
    assessment = _assess()

    [signal] = assessment.signals
    assert signal.signal_id == "SIG-006-007"
    assert signal.category is SignalCategory.HIDDEN_SCOPE_CREEP
    assert signal.level is SCOPE_SIGNAL_LEVEL
    assert [s.signal_id for s in assessment.all_signals] == [
        "SIG-006-004",
        "SIG-006-005",
        "SIG-006-006",
        "SIG-006-007",
    ]


def test_suspected_injections_are_kept() -> None:
    assert _assess().suspected_injections == OUTPUT.suspected_injections


def test_an_empty_output_gives_an_empty_assessment() -> None:
    assessment = _assess(ScopeAnalystOutput())
    assert assessment.cr_candidates == ()
    assert assessment.all_signals == ()


def test_an_ordinal_past_999_is_refused() -> None:
    with pytest.raises(ValueError, match="ordinal"):
        _assess(first_ordinal=999)


def test_reopened_work_items_without_a_judgement_are_listed_as_unjudged() -> None:
    assessment = assess_scope_analyst_output(
        OUTPUT, week=WEEK, reopened_ids=frozenset({"R-3", "R-1", "R-0"}), first_ordinal=1
    )
    assert assessment.unjudged == ("R-0", "R-3")
    assert _assess().unjudged == ()
