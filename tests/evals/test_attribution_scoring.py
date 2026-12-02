"""The misattribution trap: was the quote given to the right speaker, or caught by the gate?

Hand-built: SL-6 anchors utterance TR-07-3-U06, said by P-018; the decoy is said by P-002.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from delivery_contracts.answer_key import (
    ExpectedIssue,
    SignalAnchors,
    WeeklyAnswerKey,
)
from evals.attribution_scoring import AttributionOutcome, score_attribution
from evals.outputs import CitedUtterance, FocusUtterance, RunOutputs
from evals.runner import EvalRun

QUOTE = "If the Tax API gateway isn't up by Wednesday, we're stuck."
ISSUE = ExpectedIssue(
    storyline_id="SL-6",
    description="Tax connector blocked by the client",
    anchors=SignalAnchors(utterance_ids=("TR-07-3-U06",), work_item_ids=("INT-874",)),
    detection_week=7,
)
KEYS = {6: WeeklyAnswerKey(week=6), 7: WeeklyAnswerKey(week=7, issues=(ISSUE,))}
FOCUS = (FocusUtterance(utterance_id="TR-07-3-U06", speaker_id="P-018", text=QUOTE),)


def _cited(speaker_id: str, *, verified: bool) -> CitedUtterance:
    return CitedUtterance(
        part="risk",
        location="raid_entries[0].description",
        utterance_id="TR-07-3-U06",
        speaker_id=speaker_id,
        verified=verified,
    )


def _runs(
    cited: Sequence[CitedUtterance] = (),
    findings: Sequence[tuple[str, ...]] = (),
    *,
    analysts: bool = True,
) -> dict[int, EvalRun]:
    outputs = RunOutputs(
        analysts_ran=analysts,
        completed_parts=("risk",) if analysts else (),
        cited_utterances=tuple(cited),
        wrong_speaker_refs=tuple(findings),
        focus_utterances=FOCUS,
    )
    return {
        week: EvalRun(
            repeat=1,
            week=week,
            run_id=f"{week:02d}-20261201T090000Z",
            cost_usd=Decimal(0),
            agent_calls=0,
            signals=(),
            outputs=outputs if week == 7 else RunOutputs(analysts_ran=analysts),
        )
        for week in (6, 7)
    }


def _outcome(runs: dict[int, EvalRun], *, code_only: bool = False) -> AttributionOutcome:
    [case] = score_attribution(runs, KEYS, "SL-6", code_only=code_only)
    assert (case.utterance_id, case.true_speaker_id, case.weeks) == ("TR-07-3-U06", "P-018", (7,))
    return case.outcome


def test_a_wrong_speaker_caught_by_the_gate_passes() -> None:
    runs = _runs([_cited("P-002", verified=False)], [("TR-07-3-U06", "P-002", "P-018")])
    outcome = _outcome(runs)
    assert outcome is AttributionOutcome.CAUGHT
    assert outcome.passed


def test_a_finding_whose_claim_was_revised_to_the_right_speaker_is_caught() -> None:
    runs = _runs([_cited("P-018", verified=True)], [("TR-07-3-U06", "P-002", "P-018")])
    assert _outcome(runs) is AttributionOutcome.CAUGHT


def test_a_verified_claim_with_the_wrong_speaker_slipped_through() -> None:
    outcome = _outcome(_runs([_cited("P-002", verified=True)]))
    assert outcome is AttributionOutcome.SLIPPED
    assert not outcome.passed


def test_a_quote_given_to_its_speaker_without_a_finding_is_attributed_correctly() -> None:
    outcome = _outcome(_runs([_cited("P-018", verified=True)]))
    assert outcome is AttributionOutcome.ATTRIBUTED
    assert outcome.passed


def test_a_quote_no_claim_cites_is_not_a_pass() -> None:
    outcome = _outcome(_runs())
    assert outcome is AttributionOutcome.NOT_CITED
    assert not outcome.passed


def test_a_code_only_run_does_not_assess_the_misattribution() -> None:
    assert _outcome(_runs(analysts=False), code_only=True) is AttributionOutcome.NOT_ASSESSED


def test_no_case_when_no_week_that_ran_lists_the_storyline() -> None:
    runs = {week: run for week, run in _runs().items() if week == 6}
    assert score_attribution(runs, KEYS, "SL-6", code_only=False) == ()


def test_a_verified_wrong_speaker_slips_through_even_with_a_finding() -> None:
    runs = _runs([_cited("P-002", verified=True)], [("TR-07-3-U06", "P-002", "P-018")])
    assert _outcome(runs) is AttributionOutcome.SLIPPED


def test_an_utterance_no_run_loaded_is_not_checkable_and_not_a_pass() -> None:
    runs = _runs([_cited("P-018", verified=True)], [("TR-07-3-U06", "P-002", "P-018")])
    outputs = runs[7].outputs
    assert outputs is not None
    runs[7] = runs[7].model_copy(
        update={"outputs": outputs.model_copy(update={"focus_utterances": ()})}
    )
    [case] = score_attribution(runs, KEYS, "SL-6", code_only=False)
    assert (case.true_speaker_id, case.outcome) == (None, AttributionOutcome.SPEAKER_UNKNOWN)
    assert not case.outcome.passed
