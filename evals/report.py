"""Build the eval report (``evals/report.md``) from stored eval results (FR-55, FR-69).

A pure function of the stored results, the names of skipped result folders, the dev answer
key and the matcher changelog: no I/O, no clock, no model. The same inputs give the same
text byte for byte. Every number is read from a stored result (computed by the scorers) or
counted here from the answer key (G-8) and cites its source; eval folders are named by eval
ID only, never by path.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import Protocol

from delivery_contracts.answer_key import (
    AnswerKey,
    CRSourceType,
    DataDefectType,
    WeeklyAnswerKey,
)
from evals.followup_scoring import followup_cost_unknown
from evals.injection_scoring import seeded_injections
from evals.matcher_changes import MatcherChange
from evals.report_context import SEED_NAMES, ReportContext, layer
from evals.report_failures import known_failures
from evals.report_format import Source, bullets, escape, money, table
from evals.report_sections import (
    cost,
    followup,
    headline,
    human_caught,
    lead_time,
    repeats,
    scores_text,
    smoke,
    trap_cases,
)
from evals.report_text import (
    CASE_TYPES_WHY,
    CHANGES_TEXT,
    CODE_ONLY_NOTE,
    GOLDEN_SET_TEXT,
    HELDOUT_NOT_RUN,
    INTRO,
    JUDGE_NOT_RUN,
    JUDGE_TEXT,
    LIMITATIONS,
    MAKE_ONE_TEXT,
    NO_CHANGES_TEXT,
    NO_SKIPPED_TEXT,
    RESULT_NOT_STORED,
    SELECTION_TEXT,
    SKIPPED_TITLE,
    TITLE,
)
from evals.result import EvalResult
from evals.runner import DEV_SEED, HELDOUT_SEED, SEED_FOLDERS

Section = Callable[[ReportContext], list[str]]


def _model(result: EvalResult) -> str:
    if result.code_only:
        return "code-only"
    return f"agent parts: {', '.join(result.agent_parts)}"


def _quoted_lines(ctx: ReportContext) -> list[str]:
    lines: list[str] = []
    for seed, quoted in ((DEV_SEED, ctx.dev), (HELDOUT_SEED, ctx.heldout)):
        name = SEED_NAMES[seed]
        if quoted is not None:
            lines.append(
                f"- Quoted for {name}: {Source(quoted.result.eval_id).link}, {quoted.rule}."
            )
        elif seed == HELDOUT_SEED:
            lines.append(f"- Quoted for {name}: {HELDOUT_NOT_RUN}.")
        else:
            lines.append(f"- Quoted for {name}: no full eval stored.")
    lines += ["", SELECTION_TEXT]
    for seed, quoted in ((DEV_SEED, ctx.dev), (HELDOUT_SEED, ctx.heldout)):
        if quoted is not None and quoted.result.code_only:
            lines += ["", CODE_ONLY_NOTE.format(seed=SEED_NAMES[seed])]
    return lines


def _skipped_lines(skipped: Sequence[str]) -> list[str]:
    if not skipped:
        return [NO_SKIPPED_TEXT]
    return [SKIPPED_TITLE, "", *(f"- {name}" for name in skipped)]


def evals_read(ctx: ReportContext) -> list[str]:
    """Every stored eval read, which one is quoted per seed, and the skipped folders."""
    if not ctx.results:
        return [MAKE_ONE_TEXT, "", *_skipped_lines(ctx.skipped)]
    rows = [
        [
            Source(item.eval_id).link,
            SEED_NAMES.get(item.request.seed, item.request.seed),
            layer(item),
            f"{item.request.first_week}-{item.request.last_week}",
            str(item.request.repeats),
            _model(item),
        ]
        for item in ctx.results
    ]
    header = ["Eval", "Seed", "Layer", "Weeks", "Repeats", "Model"]
    return [*table(header, rows), "", *_quoted_lines(ctx), "", *_skipped_lines(ctx.skipped)]


def judge(ctx: ReportContext) -> list[str]:
    """The judge's calibration status: never an invented value."""
    del ctx
    return [f"Judge calibration: {JUDGE_NOT_RUN}.", "", JUDGE_TEXT]


def _change_cell(ctx: ReportContext, eval_id: str) -> str:
    stored = ctx.stored(eval_id)
    if stored is None:
        return f"{escape(eval_id)}: {RESULT_NOT_STORED}"
    return scores_text(stored)


def matcher_changes(ctx: ReportContext) -> list[str]:
    """Each matcher change with the stored scores before and after it."""
    if not ctx.changes:
        return [NO_CHANGES_TEXT]
    rows = [
        [
            change.date.isoformat(),
            escape(change.description),
            escape(change.reason),
            _change_cell(ctx, change.before_eval_id),
            _change_cell(ctx, change.after_eval_id),
        ]
        for change in ctx.changes
    ]
    return [CHANGES_TEXT, "", *table(["Date", "Change", "Reason", "Before", "After"], rows)]


class _Dated(Protocol):
    @property
    def detection_week(self) -> int: ...


def _seeded(key: AnswerKey, items: Callable[[WeeklyAnswerKey], Iterable[_Dated]]) -> int:
    """Cases counted once, in the week they are seeded (their detection week)."""
    return sum(
        1 for weekly in key.weeks for item in items(weekly) if item.detection_week == weekly.week
    )


def _case_rows(key: AnswerKey) -> list[list[str]]:
    why = CASE_TYPES_WHY
    crs = Counter(
        item.source_type
        for weekly in key.weeks
        for item in weekly.cr_candidates
        if item.detection_week == weekly.week
    )
    defects = Counter(
        item.defect_type
        for weekly in key.weeks
        for item in weekly.data_defects
        if item.detection_week == weekly.week
    )
    rag_subjects = {(r.subject_type, r.subject_id) for w in key.weeks for r in w.rag_statuses}
    injections = sum(1 for weekly in key.weeks for _ in seeded_injections(weekly))
    rows = [
        ["Storylines", str(len(key.storylines)), why["Storylines"]],
        ["Expected Signals", str(_seeded(key, lambda w: w.signals)), why["Expected Signals"]],
        ["Risks", str(_seeded(key, lambda w: w.risks)), why["Risks"]],
        ["Issues", str(_seeded(key, lambda w: w.issues)), why["Issues"]],
        ["CR Candidates", str(crs.total()), why["CR Candidates"]],
    ]
    rows += [[f"CR Candidates: {kind.value}", str(crs[kind]), ""] for kind in CRSourceType]
    rows.append(["Data defects", str(defects.total()), why["Data defects"]])
    rows += [[f"Data defects: {kind.value}", str(defects[kind]), ""] for kind in DataDefectType]
    rows += [
        ["Prompt injections", str(injections), why["Prompt injections"]],
        ["RAG Status subjects", str(len(rag_subjects)), why["RAG Status subjects"]],
        ["Follow-up question", str(len((key.follow_up,))), why["Follow-up question"]],
        ["Follow-up Pareto SKUs", str(len(key.follow_up.pareto_sku_ids)), ""],
    ]
    return rows


def golden_set(ctx: ReportContext) -> list[str]:
    """The storylines and the seeded cases by type, counted from the answer key."""
    key = ctx.key
    storylines = [
        [s.storyline_id, escape(s.name), str(s.start_week), str(s.detection_week)]
        for s in key.storylines
    ]
    return [
        GOLDEN_SET_TEXT.format(folder=SEED_FOLDERS[DEV_SEED]),
        "",
        *table(["Storyline", "Name", "Start week", "Detection week"], storylines),
        "",
        *table(["Case type", "Seeded cases", "Why it was chosen"], _case_rows(key)),
    ]


def limitations(ctx: ReportContext) -> list[str]:
    """What the scores cannot show."""
    del ctx
    return [f"- {item}" for item in LIMITATIONS]


def _repeats(count: int) -> str:
    return "1 repeat" if count == 1 else f"{count} repeats"


def _eval_section(result: EvalResult) -> list[str]:
    execution = result.execution
    asked = result.followup if result.followup and result.followup.followup_id else None
    spend = f"Week-run spend {money(execution.spent_usd)} of the {money(execution.cap_usd)} cap"
    if asked is not None:
        spend += f"; Follow-up {money(asked.cost_usd)}"
    unknown = execution.spend_unknown or followup_cost_unknown(result.followup)
    facts = [
        f"Seed {SEED_NAMES.get(result.request.seed, result.request.seed)}, Program "
        f"{result.program_id}, {layer(result)}, weeks {result.request.first_week}-"
        f"{result.request.last_week}, {_repeats(result.request.repeats)}, {_model(result)}",
        spend + ("; a cost was not reported, so the spend is unknown" if unknown else ""),
    ]
    if execution.shortfall:
        missing = ", ".join(f"repeat {run.repeat} week {run.week}" for run in execution.shortfall)
        facts.append(f"Runs not made (spend cap reached): {missing}")
    facts += [f"Answer-key addition: {item.reason}" for item in result.additions]
    rows = [
        [str(run.repeat), str(run.week), run.run_id, str(run.agent_calls), money(run.cost_usd)]
        for run in execution.runs
    ]
    header = ["Repeat", "Week", "Run ID", "Agent calls", "Cost"]
    return [
        f"### {result.eval_id}",
        "",
        *bullets(facts),
        "",
        *table([*header, "Trace"], [[*row, Source(result.eval_id).trace] for row in rows]),
        "",
    ]


def eval_runs(ctx: ReportContext) -> list[str]:
    """One anchored section per stored eval, with its week runs."""
    if not ctx.results:
        return [MAKE_ONE_TEXT]
    return [line for result in ctx.results for line in _eval_section(result)][:-1]


SECTIONS: tuple[tuple[str, Section], ...] = (
    ("Evals read", evals_read),
    ("Headline metrics (dev | held-out)", headline),
    ("Detection lead time per storyline", lead_time),
    ("Repeats", repeats),
    ("Judge calibration", judge),
    ("Cost per run and per layer", cost),
    ("Follow-up case", followup),
    ("Errors caught by people (SM-C3)", human_caught),
    ("Known failures", known_failures),
    ("Trap and detail cases", trap_cases),
    ("Smoke eval", smoke),
    ("Matcher changes", matcher_changes),
    ("How the golden set is seeded", golden_set),
    ("Limitations", limitations),
    ("Eval runs", eval_runs),
)


def build_report(
    results: Sequence[EvalResult],
    skipped: Sequence[str],
    key: AnswerKey,
    changes: Sequence[MatcherChange],
) -> str:
    """Return the eval report as Markdown, built only from its inputs."""
    ctx = ReportContext(
        results=tuple(sorted(results, key=lambda item: item.eval_id)),
        skipped=tuple(sorted(skipped)),
        key=key,
        changes=tuple(changes),
    )
    lines = [TITLE, "", INTRO]
    for title, section in SECTIONS:
        lines += ["", f"## {title}", "", *section(ctx)]
    return "\n".join(lines) + "\n"
