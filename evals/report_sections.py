"""The result sections of the eval report: scores, lead time, repeats, cost, cases (Story 4.5).

Each function returns a section's body as Markdown lines. Every number is read from a
stored result (the scorers computed it) and cites its eval and trace.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal

from evals.followup_scoring import FollowupCase, FollowupOutcome, followup_cost_unknown
from evals.repeats import ScoreKind, ScoreName, ScoreSummary
from evals.report_context import SEED_NAMES, Quoted, ReportContext, layer
from evals.report_format import Source, bullets, count, escape, money, rate, score_number, table
from evals.report_text import (
    COST_TEXT,
    HELDOUT_NOT_RUN,
    MAKE_ONE_TEXT,
    NO_DETAILS_TEXT,
    NO_FOLLOWUP_TEXT,
    NO_SMOKE_TEXT,
    REPEATS_TEXT,
    UNITS_TEXT,
)
from evals.result import EvalResult, RepeatScore
from evals.risk_scoring import NOT_ASSESSED_TEXT
from evals.scoring import Scorecard, StorylineOutcome, StorylineStatus
from evals.smoke import smoke_lines
from evals.trap_report import stability_lines, trap_lines

NO_FULL_EVAL_CELL = "no full eval stored"
SCORE_LABELS = {
    ScoreName.DATA_DEFECTS: "Data defects found by code checks (distinct seeded defects)",
    ScoreName.RECALL: "Recall (over expected Signal week listings)",
}
"""Report labels that name a score's unit where the console name leaves it open."""


def _label(name: ScoreName) -> str:
    return SCORE_LABELS.get(name, name.value)


def source(result: EvalResult) -> Source:
    """The source of a number read from ``result``: its eval, with no trace."""
    return Source(eval_id=result.eval_id)


def _summary(result: EvalResult, name: ScoreName) -> ScoreSummary | None:
    return next((item for item in result.summary if item.name is name), None)


def _score_cell(quoted: Quoted | None, name: ScoreName, missing: str) -> str:
    if quoted is None:
        return missing
    src = source(quoted.result)
    item = _summary(quoted.result, name)
    if item is None or item.median is None or item.minimum is None or item.maximum is None:
        return src.cite(NOT_ASSESSED_TEXT if quoted.result.code_only else "no value")
    if item.kind is ScoreKind.DETERMINISTIC:
        return src.cite(score_number(name, item.median))
    text = (
        f"median {score_number(name, item.median)} (min {score_number(name, item.minimum)}, "
        f"max {score_number(name, item.maximum)}) over {item.runs} runs"
    )
    if item.needs_more_runs:
        text += f"; needs {item.quoted_runs} runs before it counts"
    return src.cite(text)


def _target_cell(quoted: Quoted | None, name: ScoreName) -> str:
    item = None if quoted is None else _summary(quoted.result, name)
    if quoted is None or item is None or item.threshold is None:
        return "none"
    return source(quoted.result).cite(f"≥ {score_number(name, item.threshold)}, provisional")


def headline(ctx: ReportContext) -> list[str]:
    """Each score to quote, dev and held-out side by side."""
    if ctx.dev is None and ctx.heldout is None:
        return [ctx.missing_text]
    shown = ctx.dev or ctx.heldout
    rows = []
    for name in ScoreName:
        item = None if shown is None else _summary(shown.result, name)
        rows.append(
            [
                _label(name),
                _score_cell(ctx.dev, name, NO_FULL_EVAL_CELL),
                _score_cell(ctx.heldout, name, HELDOUT_NOT_RUN),
                _target_cell(shown, name),
                "-" if item is None else item.kind.value,
            ]
        )
    return table(["Score", "dev", "held-out", "Target", "Kind"], rows)


def _weeks(count_: int) -> str:
    return f"{count_} week" if count_ == 1 else f"{count_} weeks"


def lead_text(outcome: StorylineOutcome) -> str:
    """A storyline's first raised week and status, e.g. ``week 3, on time, 1 week early``."""
    if outcome.first_raised_week is None:
        return outcome.status.value
    text = f"week {outcome.first_raised_week}, {outcome.status.value}"
    if outcome.weeks_early:
        text += f", {_weeks(outcome.weeks_early)} early"
    elif outcome.status is StorylineStatus.LATE:
        text += f", {_weeks(outcome.first_raised_week - outcome.detection_week)} late"
    return text


def _outcome(card: Scorecard, storyline_id: str) -> str:
    found = [item for item in card.storylines if item.storyline_id == storyline_id]
    return lead_text(found[0]) if found else "-"


def repeat_header(scores: Sequence[RepeatScore]) -> list[str]:
    """One column title per repeat."""
    return [f"Repeat {score.repeat}" for score in scores]


def lead_time(ctx: ReportContext) -> list[str]:
    """Each storyline's first raised week against its detection week, per repeat."""
    if ctx.dev is None or not ctx.dev.result.scorecards:
        return [ctx.missing_text]
    result = ctx.dev.result
    src = source(result)
    rows = [
        [
            escape(f"{first.storyline_id} {first.name}"),
            src.cite(str(first.detection_week)),
            *(
                src.cite(_outcome(score.scorecard, first.storyline_id))
                for score in result.scorecards
            ),
        ]
        for first in result.scorecards[0].scorecard.storylines
    ]
    return table(["Storyline", "Detection week", *repeat_header(result.scorecards)], rows)


def _optional_rate(value: Decimal | None) -> str:
    return "n/a" if value is None else rate(value)


def repeats(ctx: ReportContext) -> list[str]:
    """Each repeat's scores, then each score's spread over the repeats."""
    if ctx.dev is None:
        return [ctx.missing_text]
    result = ctx.dev.result
    src = source(result)
    per_repeat = [
        [
            src.cite(str(score.repeat)),
            src.cite(str(score.scorecard.on_time_count)),
            src.cite(_optional_rate(score.scorecard.precision)),
            src.cite(_optional_rate(score.scorecard.recall)),
            src.cite(
                f"{score.scorecard.found_defect_count} of {score.scorecard.expected_defect_count}"
            ),
        ]
        for score in result.scorecards
    ]
    spread = [
        [
            _label(item.name),
            item.kind.value,
            src.cite(str(item.runs)),
            *(
                "-" if value is None else src.cite(score_number(item.name, value))
                for value in (item.median, item.minimum, item.maximum)
            ),
            "yes" if item.needs_more_runs else "no",
        ]
        for item in result.summary
    ]
    header = [
        "Repeat",
        "Storylines on time",
        "Precision",
        "Recall",
        "Data defect week listings found",
    ]
    return [
        REPEATS_TEXT,
        "",
        UNITS_TEXT,
        "",
        *table(header, per_repeat),
        "",
        *table(["Score", "Kind", "Runs", "Median", "Min", "Max", "Needs more runs"], spread),
    ]


def _asked(case: FollowupCase | None) -> FollowupCase | None:
    return case if case is not None and case.followup_id is not None else None


def _layer_row(result: EvalResult) -> list[str]:
    src = source(result)
    execution = result.execution
    asked = _asked(result.followup)
    followup_src = Source(result.eval_id, None if asked is None else asked.trace_link)
    total: Decimal | None = execution.spent_usd
    if asked is not None:
        total = None if asked.cost_usd is None else execution.spent_usd + asked.cost_usd
    unknown = execution.spend_unknown or followup_cost_unknown(result.followup)
    return [
        layer(result),
        src.link,
        src.cite(str(len(execution.runs))),
        src.cite(money(execution.spent_usd)),
        "none" if asked is None else followup_src.cite(money(asked.cost_usd)),
        src.cite(money(total)),
        src.cite(money(execution.cap_usd)),
        "yes" if unknown else "no",
    ]


def _run_rows(result: EvalResult) -> list[list[str]]:
    src = source(result)
    return [
        [
            src.link,
            f"repeat {run.repeat}, week {run.week}",
            run.run_id,
            src.cite(str(run.agent_calls)),
            src.cite(money(run.cost_usd)),
        ]
        for run in result.execution.runs
    ]


def cost(ctx: ReportContext) -> list[str]:
    """Spend per stored eval, grouped by layer, then per run of the quoted evals."""
    if not ctx.results:
        return [MAKE_ONE_TEXT]
    ordered = sorted(ctx.results, key=lambda item: (item.smoke is not None, item.eval_id))
    header = ["Layer", "Eval", "Week runs", "Week-run spend", "Follow-up cost", "Total", "Cap"]
    lines = [COST_TEXT, "", *table([*header, "Spend unknown"], [_layer_row(r) for r in ordered])]
    quoted = [item.result for item in (ctx.dev, ctx.heldout) if item is not None]
    if quoted:
        rows = [row for result in quoted for row in _run_rows(result)]
        lines += ["", *table(["Eval", "Run", "Run ID", "Agent calls", "Cost"], rows)]
    return lines


def _followup_rows(case: FollowupCase, src: Source) -> list[list[str]]:
    outcome = case.outcome.value
    if case.outcome is FollowupOutcome.NOT_RUN and case.reason is not None:
        outcome += f": {case.reason}"
    rows = [["Outcome", src.cite(escape(outcome))], ["Question", escape(case.question)]]
    if case.answered:
        cited = "yes" if case.every_claim_cited else "no"
        rows += [
            [
                "SKUs matching the answer key",
                src.cite(f"{case.matched_count} of {len(case.expected_sku_ids)}"),
            ],
            ["Missing SKUs", escape(", ".join(case.missing_sku_ids)) or "none"],
            ["Extra SKUs", escape(", ".join(case.extra_sku_ids)) or "none"],
            ["Every Claim cited", src.cite(f"{cited}, {case.cited_claims} of {case.claims}")],
        ]
    elif case.error is not None or (case.reason is not None and case.followup_id is not None):
        what = f"error: {case.error}" if case.error is not None else f"no answer: {case.reason}"
        rows.append(["Answer", escape(what)])
    if case.followup_id is not None:
        rows += [["Cost", src.cite(money(case.cost_usd))], ["Trace", src.trace]]
    return rows


def followup(ctx: ReportContext) -> list[str]:
    """The Follow-up case (UJ-1) of the quoted dev eval."""
    if ctx.dev is None:
        return [ctx.missing_text]
    result = ctx.dev.result
    case = result.followup
    if case is None:
        return [NO_FOLLOWUP_TEXT]
    src = Source(result.eval_id, case.trace_link)
    return table(["Follow-up case", "Value"], _followup_rows(case, src))


def human_caught(ctx: ReportContext) -> list[str]:
    """Errors people caught that checks missed, in total and by error type."""
    if ctx.dev is None:
        return [ctx.missing_text]
    result = ctx.dev.result
    src = source(result)
    caught = result.human_caught
    rows = [["Total", src.cite(str(caught.total))]]
    rows += [[item.error_type.value, src.cite(str(item.count))] for item in caught.by_type]
    return table(["Error type", "Count"], rows)


def trap_cases(ctx: ReportContext) -> list[str]:
    """The trap and detail cases of each repeat of the quoted dev eval."""
    if ctx.dev is None:
        return [ctx.missing_text]
    result = ctx.dev.result
    src = source(result)
    lines: list[str] = []
    for score in result.scorecards:
        body = [NO_DETAILS_TEXT] if score.details is None else trap_lines(score.details)[1:]
        lines += [f"{src.cite(f'Repeat {score.repeat}')}:", "", *bullets(body), ""]
    stability = stability_lines(result.risk_stability, len(result.scorecards))
    return [*lines, f"{src.cite('Risk stability')}:", "", *bullets(stability)]


def smoke(ctx: ReportContext) -> list[str]:
    """The latest stored smoke eval: catalogue evals 1, 4, 5 and 7."""
    if not ctx.results:
        return [MAKE_ONE_TEXT]
    stored = [
        (item, item.smoke) for item in ctx.results if item.smoke is not None and item.scorecards
    ]
    if not stored:
        return [NO_SMOKE_TEXT]
    latest, week = stored[-1]
    seed = SEED_NAMES.get(latest.request.seed, latest.request.seed)
    head = source(latest).cite(f"Latest smoke eval, seed {seed}")
    return [f"{head}:", "", *bullets(smoke_lines(latest.scorecards[0], week))]


def scores_text(result: EvalResult) -> str:
    """Storylines on time, precision and recall of a stored result, each citing it."""
    src = source(result)
    if result.summary:
        values = {item.name: item.median for item in result.summary}
        on_time = values.get(ScoreName.STORYLINES_ON_TIME)
        precision = values.get(ScoreName.PRECISION)
        recall = values.get(ScoreName.RECALL)
    elif result.scorecards:
        card = result.scorecards[0].scorecard
        on_time, precision, recall = Decimal(card.on_time_count), card.precision, card.recall
    else:
        return src.cite("no scores")
    return "; ".join(
        (
            f"on time {src.cite('n/a' if on_time is None else count(on_time))}",
            f"precision {src.cite(_optional_rate(precision))}",
            f"recall {src.cite(_optional_rate(recall))}",
        )
    )
