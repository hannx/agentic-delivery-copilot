"""CR Candidate recall per source type and data defects per type, scored by code.

Hand-checked: the key lists one Transcript phrase CR Candidate (TR-06-2-U06 + FIN-481) in
weeks 6 and 7, one Reopened Work Item CR Candidate (FIN-481) in week 7, and the defects
"Hours on wrong Work Item" on FIN-503 (weeks 8-9) and "Duplicate" on SCM-585 + SCM-590
(week 8).
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from delivery_contracts.answer_key import (
    CRSourceType,
    DataDefectType,
    ExpectedCRCandidate,
    ExpectedDataDefect,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
    WeeklyAnswerKey,
)
from delivery_contracts.signals import Signal, UtteranceCitation
from evals.detail_scoring import TypeRecall, cr_recall, defect_recall
from evals.outputs import CRCandidateOutput, RunOutputs
from evals.runner import EvalRun

PHRASE = ExpectedCRCandidate(
    storyline_id="SL-3",
    description="Phrase",
    source_type=CRSourceType.TRANSCRIPT_PHRASE,
    anchors=SignalAnchors(utterance_ids=("TR-06-2-U06",), work_item_ids=("FIN-481",)),
    detection_week=6,
)
REOPENED = ExpectedCRCandidate(
    storyline_id="SL-3",
    description="Reopened",
    source_type=CRSourceType.REOPENED_WORK_ITEM,
    anchors=SignalAnchors(work_item_ids=("FIN-481",)),
    detection_week=6,
)
WRONG_ITEM = ExpectedDataDefect(
    defect_type=DataDefectType.HOURS_ON_WRONG_WORK_ITEM,
    work_item_ids=("FIN-503",),
    detection_week=8,
)
DUPLICATE = ExpectedDataDefect(
    defect_type=DataDefectType.DUPLICATE, work_item_ids=("SCM-585", "SCM-590"), detection_week=8
)
KEYS = {
    6: WeeklyAnswerKey(week=6, cr_candidates=(PHRASE,)),
    7: WeeklyAnswerKey(week=7, cr_candidates=(PHRASE, REOPENED)),
    8: WeeklyAnswerKey(week=8, data_defects=(WRONG_ITEM, DUPLICATE)),
    9: WeeklyAnswerKey(week=9, data_defects=(WRONG_ITEM,)),
}


def _signal(week: int, category: SignalCategory, anchors: SignalAnchors) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-001",
        category=category,
        anchors=anchors,
        citations=(UtteranceCitation(utterance_id="TR-06-2-U06", speaker_id="P-007"),),
        week=week,
        level=RiskLevel.MEDIUM,
        description="Produced",
    )


def _cr(week: int, source_type: CRSourceType, anchors: SignalAnchors) -> CRCandidateOutput:
    signal = _signal(week, SignalCategory.HIDDEN_SCOPE_CREEP, anchors)
    return CRCandidateOutput(
        cr_candidate_id=signal.signal_id, source_type=source_type, signal=signal
    )


def _run(
    week: int, crs: Sequence[CRCandidateOutput] = (), signals: Sequence[Signal] = ()
) -> EvalRun:
    return EvalRun(
        repeat=1,
        week=week,
        run_id=f"{week:02d}-20261201T090000Z",
        cost_usd=Decimal(0),
        agent_calls=0,
        signals=tuple(signals),
        outputs=RunOutputs(analysts_ran=True, completed_parts=("scope",), cr_candidates=tuple(crs)),
    )


def test_a_phrase_cr_citing_the_keys_utterance_is_found_under_its_source_type() -> None:
    produced = _cr(6, CRSourceType.TRANSCRIPT_PHRASE, SignalAnchors(utterance_ids=("TR-06-2-U06",)))
    runs = {6: _run(6, [produced]), 7: _run(7)}
    assert cr_recall(runs, KEYS, code_only=False) == (
        TypeRecall(type="Transcript phrase", expected=1, found=1),
        TypeRecall(type="Reopened Work Item", expected=1, found=0, not_found=("FIN-481",)),
    )


def test_a_cr_of_another_source_type_on_the_same_anchors_is_not_found() -> None:
    produced = _cr(
        6,
        CRSourceType.CONTRADICTION,
        SignalAnchors(utterance_ids=("TR-06-2-U06",), work_item_ids=("FIN-481",)),
    )
    [phrase, _] = cr_recall({6: _run(6, [produced]), 7: _run(7)}, KEYS, code_only=False)
    assert (phrase.found, phrase.not_found) == (0, ("FIN-481, TR-06-2-U06",))


def test_a_cr_listed_in_two_weeks_counts_once_and_is_found_in_either() -> None:
    produced = _cr(7, CRSourceType.TRANSCRIPT_PHRASE, SignalAnchors(work_item_ids=("FIN-481",)))
    [phrase, _] = cr_recall({6: _run(6), 7: _run(7, [produced])}, KEYS, code_only=False)
    assert (phrase.expected, phrase.found) == (1, 1)


def test_cr_recall_is_not_assessed_in_a_code_only_run() -> None:
    [phrase, reopened] = cr_recall({6: _run(6), 7: _run(7)}, KEYS, code_only=True)
    assert (phrase.expected, phrase.found, reopened.found) == (1, None, None)


def test_only_cr_candidates_of_weeks_that_ran_are_expected() -> None:
    [phrase] = cr_recall({6: _run(6)}, KEYS, code_only=False)
    assert (phrase.type, phrase.expected) == ("Transcript phrase", 1)


def test_defects_are_counted_per_type_once_and_found_in_any_listed_week() -> None:
    flag = _signal(9, SignalCategory.DATA_QUALITY, SignalAnchors(work_item_ids=("FIN-503",)))
    runs = {8: _run(8), 9: _run(9, signals=[flag])}
    assert defect_recall(runs, KEYS) == (
        TypeRecall(type="Duplicate", expected=1, found=0, not_found=("SCM-585, SCM-590",)),
        TypeRecall(type="Hours on wrong Work Item", expected=1, found=1),
    )


def test_a_defect_flag_of_another_category_does_not_count() -> None:
    burn = _signal(8, SignalCategory.LOCAL_BURN, SignalAnchors(work_item_ids=("FIN-503",)))
    [_, wrong_item] = defect_recall({8: _run(8, signals=[burn])}, KEYS)
    assert wrong_item.found == 0


def test_hours_on_the_wrong_work_item_is_not_assessed_in_a_code_only_run() -> None:
    """Only the Finance Analyst proposes this defect (PRD FR-11, Story 3.6)."""
    runs = {8: _run(8), 9: _run(9)}
    assert defect_recall(runs, KEYS, code_only=True) == (
        TypeRecall(type="Duplicate", expected=1, found=0, not_found=("SCM-585, SCM-590",)),
        TypeRecall(type="Hours on wrong Work Item", expected=1, found=None),
    )
