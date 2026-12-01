"""The Scope Analyst's output: CR Candidates it proposes and judgements on reopened Work Items."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.analyst_output import AnalystOutput, Basis
from delivery_contracts.answer_key import CRSourceType, SignalCategory
from delivery_contracts.scope import (
    CRCandidateProposal,
    ReopenedJudgement,
    ScopeAnalystOutput,
    ScopeVerdict,
)

WORK_ITEM = {"kind": "work_item", "work_item_id": "FIN-1"}
OTHER_WORK_ITEM = {"kind": "work_item", "work_item_id": "FIN-2"}
UTTERANCE = {"kind": "utterance", "utterance_id": "TR-01-1-U01", "speaker_id": "SPK-01"}


def _candidate(source_type: str, citations: list[dict[str, str]]) -> dict[str, Any]:
    return {
        "source_type": source_type,
        "description": {
            "text": "Extra work was asked for",
            "basis": "fact",
            "citations": citations,
        },
    }


def _judgement(verdict: str, citations: list[dict[str, str]] | None = None) -> dict[str, Any]:
    return {
        "work_item_id": "FIN-1",
        "verdict": verdict,
        "reason": {
            "text": "The new reports are not in its acceptance criteria",
            "basis": "inference",
            "citations": [WORK_ITEM] if citations is None else citations,
        },
    }


def test_the_verdicts_are_outside_and_within() -> None:
    assert [verdict.value for verdict in ScopeVerdict] == ["outside", "within"]


def test_a_transcript_phrase_cites_an_utterance() -> None:
    proposal = CRCandidateProposal.model_validate(
        _candidate("Transcript phrase", [UTTERANCE, WORK_ITEM])
    )

    assert proposal.source_type is CRSourceType.TRANSCRIPT_PHRASE
    assert proposal.description.basis is Basis.FACT


def test_a_transcript_phrase_without_an_utterance_is_invalid() -> None:
    with pytest.raises(ValidationError, match="needs at least one utterance"):
        CRCandidateProposal.model_validate(_candidate("Transcript phrase", [WORK_ITEM]))


def test_a_contradiction_cites_an_utterance_and_a_work_item() -> None:
    proposal = CRCandidateProposal.model_validate(
        _candidate("Contradiction", [UTTERANCE, WORK_ITEM])
    )
    assert proposal.source_type is CRSourceType.CONTRADICTION


@pytest.mark.parametrize(
    ("citations", "missing"), [([UTTERANCE], "Work Item"), ([WORK_ITEM], "utterance")]
)
def test_a_contradiction_missing_either_citation_is_invalid(
    citations: list[dict[str, str]], missing: str
) -> None:
    with pytest.raises(ValidationError, match=f"needs at least one {missing}"):
        CRCandidateProposal.model_validate(_candidate("Contradiction", citations))


def test_the_analyst_cannot_propose_a_reopened_work_item_itself() -> None:
    with pytest.raises(ValidationError):
        CRCandidateProposal.model_validate(_candidate("Reopened Work Item", [WORK_ITEM]))


def test_a_judgement_cites_the_work_item_it_judges() -> None:
    judgement = ReopenedJudgement.model_validate(_judgement("outside"))

    assert judgement.verdict is ScopeVerdict.OUTSIDE


@pytest.mark.parametrize("citations", [[], [OTHER_WORK_ITEM, UTTERANCE]])
def test_a_judgement_that_does_not_cite_its_work_item_is_invalid(
    citations: list[dict[str, str]],
) -> None:
    with pytest.raises(ValidationError, match="must cite Work Item FIN-1"):
        ReopenedJudgement.model_validate(_judgement("within", citations))


def test_the_scope_output_is_an_analyst_output_with_candidates_and_judgements() -> None:
    output = ScopeAnalystOutput.model_validate(
        {
            "cr_candidates": [_candidate("Transcript phrase", [UTTERANCE])],
            "reopened_judgements": [_judgement("outside")],
        }
    )

    assert isinstance(output, AnalystOutput)
    assert len(output.cr_candidates) == 1
    assert len(output.reopened_judgements) == 1
    assert ScopeAnalystOutput.model_validate({}).cr_candidates == ()


def test_scope_analyst_signals_must_be_category_4() -> None:
    signal = {
        "anchors": {"work_item_ids": ["FIN-1"]},
        "reason": {"text": "Extra reports", "basis": "fact", "citations": [WORK_ITEM]},
    }
    output = ScopeAnalystOutput.model_validate(
        {"signals": [{**signal, "category": SignalCategory.HIDDEN_SCOPE_CREEP}]}
    )
    assert output.signals[0].category is SignalCategory.HIDDEN_SCOPE_CREEP

    with pytest.raises(ValidationError, match="must be category 4"):
        ScopeAnalystOutput.model_validate(
            {"signals": [{**signal, "category": SignalCategory.RISK_AND_STATUS}]}
        )


def test_one_judgement_per_reopened_work_item() -> None:
    with pytest.raises(ValidationError, match="one judgement per Work Item"):
        ScopeAnalystOutput.model_validate(
            {"reopened_judgements": [_judgement("outside"), _judgement("within")]}
        )
