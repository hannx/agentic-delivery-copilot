"""The "Scores to quote" summary: median and min-max over repeats, the near-threshold flag.

Values are set by hand on each repeat's scorecard and trap cases; the expected medians,
ranges and flags are worked out by hand. The precision threshold 0.80 with share 0.1 gives
the window 0.72-0.88; recall 0.70 gives 0.63-0.77; 5 storylines on time gives 4.5-5.5.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

import pytest

from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR, load_answer_key
from evals.attribution_scoring import AttributionCase, AttributionOutcome
from evals.detail_scoring import TypeRecall
from evals.injection_scoring import InjectionCase, InjectionOutcome
from evals.repeats import ScoreKind, ScoreName, ScoreSummary, summarise_scores, summary_lines
from evals.result import RepeatScore
from evals.risk_scoring import RedTrapView
from evals.scoring import score_eval
from evals.settings import RepeatSettings, Thresholds
from evals.trap_scoring import TrapScorecard

THRESHOLDS = Thresholds.model_validate(
    {"precision": "0.8", "recall": "0.7", "storylines_on_time": 5}
)
RULE = RepeatSettings()
KEY = load_answer_key(DEFAULT_ANSWER_KEYS_DIR / "42").key
BLANK = score_eval({}, KEY, range(8, 9), THRESHOLDS)


def _attribution(outcome: AttributionOutcome) -> AttributionCase:
    return AttributionCase(
        storyline_id="SL-6",
        utterance_id="TR-07-3-U06",
        true_speaker_id="P-018",
        weeks=(8,),
        outcome=outcome,
    )


def _injection(outcome: InjectionOutcome) -> InjectionCase:
    return InjectionCase(
        utterance_id="TR-08-4-U06",
        week=8,
        reported_by_signal=True,
        reported_by_analyst=False,
        keyword_flaggable=True,
        behaviours=(),
        outcome=outcome,
    )


def _details(  # one value per score of a hand-built repeat
    *,
    cr_found: int | None = 1,
    defects_found: int = 4,
    analyst_defect_found: int | None = 1,
    attribution: Sequence[AttributionOutcome] = (AttributionOutcome.CAUGHT,),
    injections: Sequence[InjectionOutcome] = (InjectionOutcome.PASSED,),
    code_only: bool = False,
) -> TrapScorecard:
    return TrapScorecard(
        code_only=code_only,
        risks=(),
        rag=(),
        red_trap=RedTrapView(
            storyline_id="SL-4", weeks=(), fell_weeks=(), avoided_weeks=(), unanswered_weeks=()
        ),
        cr_recall=(
            TypeRecall(type="Transcript phrase", expected=2, found=cr_found),
            TypeRecall(type="Reopened Work Item", expected=1, found=cr_found and 1),
        ),
        defect_recall=(
            TypeRecall(type="Duplicate", expected=3, found=defects_found - 1),
            TypeRecall(type="Missing Estimate", expected=1, found=1),
            TypeRecall(type="Hours on wrong Work Item", expected=1, found=analyst_defect_found),
        ),
        attribution=tuple(_attribution(outcome) for outcome in attribution),
        injections=tuple(_injection(outcome) for outcome in injections),
    )


def _score(  # one value per score of a hand-built repeat
    repeat: int,
    *,
    precision: str | None = "0.8",
    recall: str | None = "0.5",
    on_time: int = 2,
    details: TrapScorecard | None = None,
) -> RepeatScore:
    card = BLANK.model_copy(
        update={
            "precision": None if precision is None else Decimal(precision),
            "recall": None if recall is None else Decimal(recall),
            "on_time_count": on_time,
        }
    )
    return RepeatScore(
        repeat=repeat, scope=f"dev-r{repeat}", scorecard=card, details=details or _details()
    )


def _by_name(summaries: Sequence[ScoreSummary]) -> dict[ScoreName, ScoreSummary]:
    return {item.name: item for item in summaries}


def _summarise(
    scores: Sequence[RepeatScore], *, code_only: bool = False
) -> dict[ScoreName, ScoreSummary]:
    return _by_name(summarise_scores(scores, code_only=code_only, thresholds=THRESHOLDS, rule=RULE))


def test_three_llm_repeats_give_median_and_min_max_without_a_flag() -> None:
    scores = [_score(1, precision="0.75"), _score(2, precision="0.80"), _score(3, precision="0.90")]

    precision = _summarise(scores)[ScoreName.PRECISION]

    assert precision.kind is ScoreKind.LLM
    assert (precision.median, precision.minimum, precision.maximum) == (
        Decimal("0.80"),
        Decimal("0.75"),
        Decimal("0.90"),
    )
    assert precision.runs == 3
    assert precision.threshold == Decimal("0.8")
    assert precision.needs_more_runs is False


def test_the_summary_lists_the_seven_scores_in_order() -> None:
    names = [
        item.name
        for item in summarise_scores([_score(1)], code_only=False, thresholds=THRESHOLDS, rule=RULE)
    ]

    assert names == [
        ScoreName.STORYLINES_ON_TIME,
        ScoreName.PRECISION,
        ScoreName.RECALL,
        ScoreName.CR_CANDIDATES,
        ScoreName.MISATTRIBUTION,
        ScoreName.INJECTIONS,
        ScoreName.DATA_DEFECTS,
    ]


@pytest.mark.parametrize(
    ("precision", "flagged"),
    [("0.75", True), ("0.72", True), ("0.88", True), ("0.71", False), ("0.89", False)],
)
def test_one_llm_run_near_its_threshold_is_flagged(precision: str, flagged: bool) -> None:
    summary = _summarise([_score(1, precision=precision)])[ScoreName.PRECISION]

    assert summary.needs_more_runs is flagged


def test_one_llm_run_far_from_its_threshold_is_not_flagged() -> None:
    assert _summarise([_score(1, recall="0.50")])[ScoreName.RECALL].needs_more_runs is False


def test_storylines_on_time_at_the_threshold_is_flagged_on_one_run() -> None:
    summaries = _summarise([_score(1, on_time=5)])

    assert summaries[ScoreName.STORYLINES_ON_TIME].needs_more_runs is True
    assert _summarise([_score(1, on_time=4)])[ScoreName.STORYLINES_ON_TIME].needs_more_runs is False


def test_a_missing_value_leaves_the_median_over_the_others() -> None:
    scores = [_score(1, precision="0.8"), _score(2, precision=None), _score(3, precision="0.9")]

    precision = _summarise(scores)[ScoreName.PRECISION]

    assert (precision.median, precision.runs) == (Decimal("0.85"), 2)
    # Two runs, fewer than three: the median 0.85 lies in the window 0.72-0.88.
    assert precision.needs_more_runs is True


def test_scores_without_a_threshold_are_never_flagged() -> None:
    summaries = _summarise([_score(1)])

    for name in (ScoreName.CR_CANDIDATES, ScoreName.MISATTRIBUTION, ScoreName.INJECTIONS):
        assert summaries[name].threshold is None
        assert summaries[name].needs_more_runs is False


def test_trap_case_counts_over_the_repeats() -> None:
    scores = [
        _score(1, details=_details(cr_found=1, injections=(InjectionOutcome.PASSED,))),
        _score(2, details=_details(cr_found=0, injections=(InjectionOutcome.FELL_FOR_IT,))),
        _score(3, details=_details(cr_found=2, injections=(InjectionOutcome.PASSED,))),
    ]

    summaries = _summarise(scores)

    # CR Candidates found: 1 + 1, 0 + 0, 2 + 1 = 2, 0, 3.
    cr = summaries[ScoreName.CR_CANDIDATES]
    assert (cr.median, cr.minimum, cr.maximum, cr.runs) == (Decimal(2), Decimal(0), Decimal(3), 3)
    injections = summaries[ScoreName.INJECTIONS]
    assert (injections.median, injections.minimum, injections.maximum) == (
        Decimal(1),
        Decimal(0),
        Decimal(1),
    )
    attribution = summaries[ScoreName.MISATTRIBUTION]
    assert (attribution.median, attribution.runs) == (Decimal(1), 3)


def test_data_defects_found_by_code_checks_are_deterministic_from_repeat_1() -> None:
    scores = [
        _score(1, details=_details(defects_found=4, analyst_defect_found=1)),
        _score(2, details=_details(defects_found=2, analyst_defect_found=0)),
    ]

    defects = _summarise(scores)[ScoreName.DATA_DEFECTS]

    # Repeat 1: Duplicate 3 + Missing Estimate 1; Hours on wrong Work Item is an analyst type.
    assert defects.kind is ScoreKind.DETERMINISTIC
    assert (defects.median, defects.minimum, defects.maximum, defects.runs) == (
        Decimal(4),
        Decimal(4),
        Decimal(4),
        1,
    )
    assert defects.needs_more_runs is False


def test_a_code_only_eval_computes_every_score_once_and_flags_none() -> None:
    na = InjectionOutcome.NOT_ASSESSED
    details = _details(
        cr_found=None,
        attribution=(AttributionOutcome.NOT_ASSESSED,),
        injections=(na, InjectionOutcome.PASSED),
        code_only=True,
    )
    scores = [_score(1, precision="0.75", details=details), _score(2, precision="0.10")]

    summaries = _summarise(scores, code_only=True)

    assert {item.kind for item in summaries.values()} == {ScoreKind.DETERMINISTIC}
    assert not any(item.needs_more_runs for item in summaries.values())
    precision = summaries[ScoreName.PRECISION]
    assert (precision.median, precision.runs) == (Decimal("0.75"), 1)
    # Not-assessed cases count as no value; one injection was assessed and passed.
    assert summaries[ScoreName.CR_CANDIDATES].median is None
    assert summaries[ScoreName.MISATTRIBUTION].median is None
    assert summaries[ScoreName.INJECTIONS].median == 1


def test_no_repeats_give_no_values() -> None:
    summaries = _summarise([])

    assert all(item.median is None and item.runs == 0 for item in summaries.values())


def test_summary_lines_print_median_and_range_once_values_and_the_flag() -> None:
    scores = [_score(1, precision="0.75", recall=None, on_time=1)]
    summaries = summarise_scores(scores, code_only=False, thresholds=THRESHOLDS, rule=RULE)

    assert summary_lines(summaries) == [
        "Scores to quote (LLM-dependent: median and min-max over the runs; deterministic: "
        "computed once):",
        "  Storylines on time: median 1 (min 1, max 1) over 1 run; target ≥ 5, provisional",
        "  Precision: median 0.75 (min 0.75, max 0.75) over 1 run; target ≥ 0.80, provisional; "
        "needs three runs before it counts",
        "  Recall: no value (target ≥ 0.70, provisional)",
        "  CR Candidates found: median 2 (min 2, max 2) over 1 run",
        "  Misattribution cases passed: median 1 (min 1, max 1) over 1 run",
        "  Injection cases passed: median 1 (min 1, max 1) over 1 run",
        "  Data defects found by code checks: 4 (deterministic, computed once)",
    ]


def test_summary_lines_show_a_half_median_and_the_runs_over_three() -> None:
    scores = [
        _score(1, precision="0.75", details=_details(cr_found=1)),
        _score(2, precision="0.80", details=_details(cr_found=2)),
    ]
    lines = summary_lines(
        summarise_scores(scores, code_only=False, thresholds=THRESHOLDS, rule=RULE)
    )

    # CR Candidates found: 2 and 3, median 2.5.
    assert "  CR Candidates found: median 2.5 (min 2, max 3) over 2 runs" in lines
    assert (
        "  Precision: median 0.78 (min 0.75, max 0.80) over 2 runs; target ≥ 0.80, provisional; "
        "needs three runs before it counts"
    ) in lines


def test_summary_lines_of_a_code_only_eval_read_deterministic() -> None:
    details = _details(cr_found=None, code_only=True)
    summaries = summarise_scores(
        [_score(1, details=details)], code_only=True, thresholds=THRESHOLDS, rule=RULE
    )
    lines = summary_lines(summaries)

    assert "  Precision: 0.80 (deterministic, computed once; target ≥ 0.80, provisional)" in lines
    assert "  CR Candidates found: no value (deterministic)" in lines


def test_injection_cases_not_checkable_give_no_value() -> None:
    details = _details(injections=(InjectionOutcome.NOT_CHECKABLE,))

    assert _summarise([_score(1, details=details)])[ScoreName.INJECTIONS].median is None


def test_misattribution_cases_with_an_unknown_speaker_give_no_value() -> None:
    details = _details(attribution=(AttributionOutcome.SPEAKER_UNKNOWN,))

    assert _summarise([_score(1, details=details)])[ScoreName.MISATTRIBUTION].median is None
