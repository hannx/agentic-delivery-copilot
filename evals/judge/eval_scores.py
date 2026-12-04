"""The judge's scores of one stored eval (``eval_runs/<eval_id>/judge.json``) and what they say.

An eval's score on a rubric is the mean per repeat, quoted as median and min-max over the
repeats (FR-52). It passes or fails only where calibration allows it
(:func:`evals.judge.calibration.threshold_block`).
"""

from __future__ import annotations

import statistics
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from pathlib import Path
from typing import Final

from evals.judge.calibration import Calibration, shown, threshold_block
from evals.judge.examples import JudgeData, RecordFile, ScoreRecord, item_id, spread
from evals.judge.items import JudgeItem
from evals.judge.prompting import judge_version
from evals.judge.rubrics import Rubric, RubricId
from evals.judge.scoring import ScoreTask
from evals.result import EvalResult
from evals.settings import EvalSettings, JudgeSettings, RepeatSettings

JUDGE_FILE: Final = "judge.json"


@dataclass(frozen=True)
class JudgeResults:
    """Everything the eval report reads about the judge."""

    settings: EvalSettings
    rubrics: Mapping[RubricId, Rubric]
    data: JudgeData
    eval_scores: Mapping[str, tuple[ScoreRecord, ...]]
    """The judge's scores of each stored eval that has some, by eval ID."""

    @property
    def has_run(self) -> bool:
        """Whether there is anything to report: a label or a judge score."""
        return bool(self.data.labels or self.data.scores or any(self.eval_scores.values()))


@dataclass(frozen=True)
class JudgeUnreadable:
    """A judge file the eval report could not read: its folder and file name, no local path."""

    file: str


def judge_file(eval_dir: Path) -> RecordFile[ScoreRecord]:
    """The judge's scores of the eval in ``eval_dir``."""
    return RecordFile(eval_dir / JUDGE_FILE, ScoreRecord)


def eval_tasks(result: EvalResult, settings: JudgeSettings) -> tuple[ScoreTask, ...]:
    """What the judge scores of ``result``: up to the set number of texts per rubric and repeat."""
    tasks: list[ScoreTask] = []
    for repeat in sorted({run.repeat for run in result.execution.runs}):
        items: dict[str, JudgeItem] = {}
        for run in result.execution.runs:
            if run.repeat == repeat and run.outputs is not None:
                for item in run.outputs.judge_items:
                    items.setdefault(item_id(item), item)
        for rubric in RubricId:
            found = [item for item in items.values() if item.rubric is rubric]
            chosen = spread(found, settings.items_per_rubric_and_repeat)
            tasks += [ScoreTask(item, repeat) for item in chosen]
    return tuple(tasks)


@dataclass(frozen=True)
class EvalRubricScore:
    """The judge's scores of one eval on one rubric.

    Attributes:
        means: The mean score of each repeat that has scores, in repeat order.
        planned: Items to score.
        scored: Items with a score.
        not_scored: Items the judge gave no valid score.
        trace_links: The traces of the scores.
    """

    means: tuple[Fraction, ...]
    planned: int
    scored: int
    not_scored: int
    trace_links: tuple[str, ...]

    @property
    def pending(self) -> int:
        """Items the judge has not been asked about yet."""
        return self.planned - self.scored - self.not_scored


def eval_rubric_score(
    result: EvalResult, records: Sequence[ScoreRecord], rubric: Rubric, settings: JudgeSettings
) -> EvalRubricScore:
    """Return the scores of ``result`` on ``rubric``, made with the current rubric and judge."""
    version = judge_version(settings.model)
    current = {
        (record.repeat, record.item_id): record
        for record in records
        if record.is_current(rubric.version, version)
    }
    tasks = [task for task in eval_tasks(result, settings) if task.item.rubric is rubric.rubric_id]
    found = [
        current[key] for task in tasks if (key := (task.repeat, item_id(task.item))) in current
    ]
    by_repeat: dict[int | None, list[int]] = {}
    for record in found:
        if record.score is not None:
            by_repeat.setdefault(record.repeat, []).append(record.score)
    scored = sum(len(scores) for scores in by_repeat.values())
    return EvalRubricScore(
        means=tuple(Fraction(sum(scores), len(scores)) for scores in by_repeat.values()),
        planned=len(tasks),
        scored=scored,
        not_scored=len(found) - scored,
        trace_links=tuple(dict.fromkeys(r.trace_link for r in found if r.trace_link)),
    )


def score_text(score: EvalRubricScore, settings: JudgeSettings) -> str:
    """The quoted score, and how many items it rests on."""
    if not score.planned:
        return "no items to score"
    text = ""
    if score.means:
        limit = Decimal(settings.pass_score)
        median = shown(statistics.median(score.means), limit)
        low, high = shown(min(score.means), limit), shown(max(score.means), limit)
        repeats = "1 repeat" if len(score.means) == 1 else f"{len(score.means)} repeats"
        text = f"median {median} (min {low}, max {high}) over {repeats}; "
    text += f"{score.scored} of {score.planned} items scored"
    if score.not_scored:
        text += f"; {score.not_scored} got no valid score"
    if score.pending:
        text += f"; unfinished: {score.pending} still to score"
    return text


def verdict_text(
    score: EvalRubricScore,
    calibration: Calibration,
    settings: JudgeSettings,
    rule: RepeatSettings,
) -> str:
    """Pass or fail, or why the score has neither."""
    if not score.means:
        return "no score"
    block = threshold_block(calibration, settings)
    if block is not None:
        return f"no pass or fail: {block}"
    if score.pending:
        return "no pass or fail: scoring is unfinished"
    if Fraction(score.scored, score.planned) < Fraction(settings.min_scored_share):
        return (
            f"no pass or fail: only {score.scored} of {score.planned} items have a score "
            f"({settings.min_scored_share} of them needed)"
        )
    median = statistics.median(score.means)
    limit = settings.pass_score
    text = f"pass ({limit} of 5 or more)" if median >= limit else f"fail (below {limit} of 5)"
    near = abs(median - limit) <= Fraction(rule.near_threshold_share) * limit
    if near and len(score.means) < rule.quoted_runs:
        text += f"; needs {rule.quoted_runs} repeats before it counts"
    return text
