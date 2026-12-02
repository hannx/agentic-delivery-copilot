"""The Known failures section of the eval report (Story 4.5).

What the quoted dev eval got wrong, per repeat: storylines not on time, false positives, and
the expected Signal and data-defect week listings not found. In a code-only eval the data
defects only analysts check are counted apart, as not assessed. Every count is read from the
stored scorecards and cites its eval.
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.answer_key import SignalAnchors
from evals.detail_scoring import ANALYST_DEFECT_TYPES
from evals.report_context import ReportContext
from evals.report_format import bullets, table
from evals.report_sections import lead_text, repeat_header, source
from evals.report_text import UNITS_TEXT
from evals.result import EvalResult, RepeatScore
from evals.risk_scoring import NOT_ASSESSED_TEXT
from evals.scoring import DefectMiss, Scorecard, StorylineStatus

NOT_ON_TIME: Final = frozenset({StorylineStatus.LATE, StorylineStatus.MISSED})
NO_STORYLINE: Final = "no storyline"


def _anchor_text(anchors: SignalAnchors) -> str:
    return ", ".join(
        anchor for _, ids in anchors for anchor in (ids if isinstance(ids, tuple) else ())
    )


def _misses_by_storyline(card: Scorecard, storyline_id: str | None) -> int:
    return sum(miss.expected.storyline_id == storyline_id for miss in card.misses)


def _defect_misses(card: Scorecard, *, code_only: bool, assessed: bool) -> list[DefectMiss]:
    """The data-defect misses that were assessed (or, with ``assessed`` False, those not)."""
    return [
        miss
        for miss in card.defect_misses
        if (code_only and miss.expected.defect_type in ANALYST_DEFECT_TYPES) is not assessed
    ]


def _failure_rows(ctx: ReportContext, result: EvalResult) -> list[list[str]]:
    src = source(result)
    cards = [score.scorecard for score in result.scorecards]
    rows = [
        ["Storylines not on time"]
        + [src.cite(str(sum(o.status in NOT_ON_TIME for o in c.storylines))) for c in cards],
        ["False positives"] + [src.cite(str(len(c.false_positives))) for c in cards],
        ["Expected Signal week listings not found"] + [src.cite(str(len(c.misses))) for c in cards],
    ]
    storylines: list[str | None] = [item.storyline_id for item in ctx.key.storylines]
    for storyline_id in [*storylines, None]:
        label = storyline_id or NO_STORYLINE
        rows.append(
            [f"Expected Signal week listings not found: {label}"]
            + [src.cite(str(_misses_by_storyline(c, storyline_id))) for c in cards]
        )
    code_only = result.code_only
    rows.append(
        ["Data defect week listings not found"]
        + [src.cite(str(len(_defect_misses(c, code_only=code_only, assessed=True)))) for c in cards]
    )
    if code_only:
        rows.append(
            [f"Data defect week listings {NOT_ASSESSED_TEXT}"]
            + [src.cite(str(len(_defect_misses(c, code_only=True, assessed=False)))) for c in cards]
        )
    return rows


def _defect_line(miss: DefectMiss, what: str) -> str:
    ids = ", ".join((*miss.expected.work_item_ids, *miss.expected.drawdown_ids))
    return f"Data defect {what}, week {miss.week}: {miss.expected.defect_type.value} {ids}"


def _failure_details(score: RepeatScore, *, code_only: bool) -> list[str]:
    card = score.scorecard
    lines = [
        f"{o.storyline_id} {o.name}: {lead_text(o)}"
        for o in card.storylines
        if o.status in NOT_ON_TIME
    ]
    lines += [
        f"False positive, week {fp.week} {fp.signal.signal_id} (category "
        f"{fp.signal.category.value}) {_anchor_text(fp.signal.anchors)}: {fp.signal.description}"
        for fp in card.false_positives
    ]
    lines += [
        _defect_line(miss, "not found")
        for miss in _defect_misses(card, code_only=code_only, assessed=True)
    ]
    lines += [
        _defect_line(miss, NOT_ASSESSED_TEXT)
        for miss in _defect_misses(card, code_only=code_only, assessed=False)
    ]
    return bullets(lines) if lines else ["- none"]


def known_failures(ctx: ReportContext) -> list[str]:
    """What the quoted dev eval got wrong, counted per repeat and then listed."""
    if ctx.dev is None:
        return [ctx.missing_text]
    result = ctx.dev.result
    src = source(result)
    header = ["Failure", *repeat_header(result.scorecards)]
    lines = [UNITS_TEXT, "", *table(header, _failure_rows(ctx, result))]
    for score in result.scorecards:
        details = _failure_details(score, code_only=result.code_only)
        lines += ["", f"{src.cite(f'Repeat {score.repeat}')}:", "", *details]
    return lines
