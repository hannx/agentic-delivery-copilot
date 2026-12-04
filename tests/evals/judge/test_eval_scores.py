"""The judge's scores of a stored eval: which items, means per repeat, pass or fail.

Means are worked out by hand: repeat 1 scored 5 and 4 is 9/2 = 4.5, repeat 2 scored 4 and 3
is 7/2 = 3.5, repeat 3 scored 4 and 4 is 4; median 4, min 3.5, max 4.5.
"""

from __future__ import annotations

from collections.abc import Callable
from fractions import Fraction

from evals.judge.calibration import Calibration
from evals.judge.eval_scores import eval_rubric_score, eval_tasks, score_text, verdict_text
from evals.judge.examples import ScoreRecord, item_id
from evals.judge.items import JudgeItem
from evals.judge.prompting import judge_version
from evals.judge.rubrics import RubricId, load_rubrics
from evals.judge.scoring import ScoreTask
from evals.outputs import RunOutputs
from evals.result import EvalResult
from evals.settings import JudgeSettings, RepeatSettings

Factory = Callable[..., EvalResult]
SETTINGS = JudgeSettings()
RULE = RepeatSettings()
RUBRIC = load_rubrics()[RubricId.RISK_DESCRIPTION]


def _with_items(result: EvalResult, *texts: str) -> EvalResult:
    """``result`` with the same items in week 1 of every repeat (and one of them in week 2)."""
    items = tuple(
        JudgeItem(rubric=RubricId.RISK_DESCRIPTION, text=text, part="risk", location=text)
        for text in texts
    )
    runs = tuple(
        run.model_copy(
            update={"outputs": RunOutputs(judge_items=items if run.week == 1 else items[:1])}
        )
        for run in result.execution.runs
    )
    execution = result.execution.model_copy(update={"runs": runs})
    return result.model_copy(update={"execution": execution})


def _record(task: ScoreTask, score: int | None) -> ScoreRecord:
    return ScoreRecord(
        item_id=item_id(task.item),
        repeat=task.repeat,
        rubric=task.item.rubric,
        rubric_version=RUBRIC.version,
        judge_version=judge_version(SETTINGS.model),
        score=score,
        reason="r",
        trace_link="https://traces.example/1",
    )


def _calibration(kappa: Fraction = Fraction(4, 5)) -> Calibration:
    return Calibration(
        rubric=RubricId.RISK_DESCRIPTION,
        kappa=kappa,
        compared=16,
        pending=0,
        not_scored=0,
        outdated=0,
        approved=True,
    )


def test_each_text_is_scored_once_per_repeat_up_to_the_limit(make_result: Factory) -> None:
    result = _with_items(make_result("eval-1", code_only=False, repeats=2), "a", "b", "c", "d")

    tasks = eval_tasks(result, SETTINGS)
    few = eval_tasks(result, SETTINGS.model_copy(update={"items_per_rubric_and_repeat": 2}))

    assert [(task.repeat, task.item.text) for task in tasks] == [
        (repeat, text) for repeat in (1, 2) for text in "abcd"
    ]
    assert [(task.repeat, task.item.text) for task in few] == [
        (1, "a"),
        (1, "c"),
        (2, "a"),
        (2, "c"),
    ]


def test_three_repeats_are_quoted_as_median_and_min_max(make_result: Factory) -> None:
    result = _with_items(make_result("eval-1", code_only=False, repeats=3), "a", "b")
    tasks = eval_tasks(result, SETTINGS)
    scores = (5, 4, 4, 3, 4, 4)
    records = [_record(task, score) for task, score in zip(tasks, scores, strict=True)]

    found = eval_rubric_score(result, records, RUBRIC, SETTINGS)

    assert found.means == (Fraction(9, 2), Fraction(7, 2), Fraction(4))
    assert (found.scored, found.planned, found.pending) == (6, 6, 0)
    text = "median 4.00 (min 3.50, max 4.50) over 3 repeats; 6 of 6 items scored"
    assert score_text(found, SETTINGS) == text
    assert found.trace_links == ("https://traces.example/1",)
    assert verdict_text(found, _calibration(), SETTINGS, RULE) == "pass (4 of 5 or more)"


def test_without_enough_agreement_there_is_no_pass_or_fail(make_result: Factory) -> None:
    result = _with_items(make_result("eval-1", code_only=False), "a")
    records = [_record(task, 5) for task in eval_tasks(result, SETTINGS)]
    found = eval_rubric_score(result, records, RUBRIC, SETTINGS)

    verdict = verdict_text(found, _calibration(Fraction(1, 2)), SETTINGS, RULE)

    assert verdict.startswith("no pass or fail: kappa 0.50 is below 0.6")


def test_one_repeat_near_the_threshold_needs_three(make_result: Factory) -> None:
    result = _with_items(make_result("eval-1", code_only=False), "a", "b", "c")
    tasks = eval_tasks(result, SETTINGS)

    # 11/3 = 3.67 is within 10% of 4 (3.6 to 4.4); 3 is not.
    near = [_record(task, score) for task, score in zip(tasks, (4, 4, 3), strict=True)]
    far = [_record(task, 3) for task in tasks]

    near_text = verdict_text(
        eval_rubric_score(result, near, RUBRIC, SETTINGS), _calibration(), SETTINGS, RULE
    )
    far_text = verdict_text(
        eval_rubric_score(result, far, RUBRIC, SETTINGS), _calibration(), SETTINGS, RULE
    )
    assert near_text == "fail (below 4 of 5); needs 3 repeats before it counts"
    assert far_text == "fail (below 4 of 5)"


def test_unfinished_scoring_and_items_without_a_score_are_said(make_result: Factory) -> None:
    result = _with_items(make_result("eval-1", code_only=False), "a", "b", "c")
    tasks = eval_tasks(result, SETTINGS)
    old = _record(tasks[2], 5).model_copy(update={"rubric_version": "old"})

    found = eval_rubric_score(
        result, [_record(tasks[0], 5), _record(tasks[1], None), old], RUBRIC, SETTINGS
    )

    assert (found.scored, found.not_scored, found.pending) == (1, 1, 1)
    text = score_text(found, SETTINGS)
    assert "1 of 3 items scored" in text
    assert "1 got no valid score" in text
    assert "unfinished: 1 still to score" in text
    verdict = verdict_text(found, _calibration(), SETTINGS, RULE)
    assert verdict == "no pass or fail: scoring is unfinished"


def test_an_eval_without_scores_says_so(make_result: Factory) -> None:
    result = make_result("eval-1", code_only=False)
    found = eval_rubric_score(result, [], RUBRIC, SETTINGS)

    assert found.planned == 0
    assert score_text(found, SETTINGS) == "no items to score"
    assert verdict_text(found, _calibration(), SETTINGS, RULE) == "no score"


def test_too_few_scored_items_give_no_verdict(make_result: Factory) -> None:
    result = _with_items(make_result("eval-1", code_only=False), *"abcdefghij")
    tasks = eval_tasks(result, SETTINGS)

    def verdict(scored: int) -> str:
        records = [_record(task, 5 if n < scored else None) for n, task in enumerate(tasks)]
        found = eval_rubric_score(result, records, RUBRIC, SETTINGS)
        return verdict_text(found, _calibration(), SETTINGS, RULE)

    assert verdict(9).startswith("pass")  # 9 of 10 is exactly 0.9
    assert verdict(8) == "no pass or fail: only 8 of 10 items have a score (0.9 of them needed)"


def test_scores_of_an_older_judge_are_to_score_again(make_result: Factory) -> None:
    result = _with_items(make_result("eval-1", code_only=False), "a")
    old = [
        _record(task, 5).model_copy(update={"judge_version": "old"})
        for task in eval_tasks(result, SETTINGS)
    ]

    found = eval_rubric_score(result, old, RUBRIC, SETTINGS)

    assert (found.scored, found.pending) == (0, 1)
