"""The "Judge calibration" section of the eval report (Story 4.3).

Per rubric: the judge's score of the quoted evals, how far the judge agrees with the author,
and pass or fail only where that agreement allows it.
"""

from __future__ import annotations

from evals.judge.calibration import Calibration, calibrate
from evals.judge.eval_scores import (
    JudgeResults,
    JudgeUnreadable,
    eval_rubric_score,
    score_text,
    verdict_text,
)
from evals.judge.examples import LABELS_FILE, SCORES_FILE
from evals.judge.prompting import judge_version
from evals.judge.rubrics import Rubric
from evals.report_context import Quoted, ReportContext
from evals.report_format import Source, escape, table
from evals.report_text import HELDOUT_NOT_RUN, JUDGE_NOT_RUN, JUDGE_TEXT

HEADER = (
    "Rubric",
    "Rubric status",
    "Judge score, dev",
    "Pass or fail, dev",
    "Judge score, held-out",
    "Pass or fail, held-out",
    "Agreement with the author (kappa)",
    "Labelled examples",
)
FILES_FOLDER = "golden/judge"
NO_EVAL = "no full eval stored"


def _traces(links: tuple[str, ...]) -> str:
    return ", ".join(Source("", link).trace for link in links) or Source("").trace


def _eval_cells(
    quoted: Quoted | None,
    missing: str,
    rubric: Rubric,
    calibration: Calibration,
    judge: JudgeResults,
) -> list[str]:
    if quoted is None:
        return [missing, "-"]
    result, settings = quoted.result, judge.settings
    records = judge.eval_scores.get(result.eval_id, ())
    score = eval_rubric_score(result, records, rubric, settings.judge)
    text = score_text(score, settings.judge)
    verdict = verdict_text(score, calibration, settings.judge, settings.repeats)
    return [f"{text} ({Source(result.eval_id).link}, {_traces(score.trace_links)})", verdict]


def _labelled(calibration: Calibration) -> str:
    text = str(calibration.compared)
    if calibration.labelled != calibration.compared:
        text = f"{calibration.labelled} labelled"
    if calibration.pending:
        text += f", {calibration.pending} not scored by the judge yet"
    if calibration.not_scored:
        text += f", {calibration.not_scored} without a valid judge score"
    if calibration.outdated:
        text += f"; {calibration.outdated} older labels do not count (the rubric's text changed)"
    return text


def _row(ctx: ReportContext, judge: JudgeResults, rubric: Rubric) -> list[str]:
    version = judge_version(judge.settings.judge.model)
    calibration = calibrate(rubric, judge.data, version)
    links = tuple(
        dict.fromkeys(
            record.trace_link
            for record in judge.data.scores
            if record.trace_link
            and record.rubric is rubric.rubric_id
            and record.is_current(rubric.version, version)
        )
    )
    kappa = "no examples compared yet"
    if calibration.compared:
        kappa = (
            f"{calibration.kappa_text(judge.settings.judge)} "
            f"([labels]({FILES_FOLDER}/{LABELS_FILE}), [scores]({FILES_FOLDER}/{SCORES_FILE}), "
            f"{_traces(links)})"
        )
    return [
        escape(rubric.title),
        rubric.status.value,
        *_eval_cells(ctx.dev, NO_EVAL, rubric, calibration, judge),
        *_eval_cells(ctx.heldout, HELDOUT_NOT_RUN, rubric, calibration, judge),
        kappa,
        _labelled(calibration),
    ]


def judge_section(ctx: ReportContext) -> list[str]:
    """The judge's scores and its calibration, or that it has not run."""
    judge = ctx.judge
    if isinstance(judge, JudgeUnreadable):
        return [f"Judge calibration could not be read: `{judge.file}` is invalid or unreadable."]
    if judge is None or not judge.has_run:
        return [f"Judge calibration: {JUDGE_NOT_RUN}", "", JUDGE_TEXT]
    rows = [_row(ctx, judge, rubric) for rubric in judge.rubrics.values()]
    return [JUDGE_TEXT, "", f"Judge model: {judge.settings.judge.model}.", "", *table(HEADER, rows)]
