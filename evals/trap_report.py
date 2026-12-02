"""Console lines of the trap and detail cases and of the cross-repeat Risk summary.

Only formatting: every count shown was computed by the scorers (``evals/*_scoring.py``).
"""

from __future__ import annotations

from collections.abc import Sequence

from evals.attribution_scoring import AttributionCase
from evals.detail_scoring import TypeRecall
from evals.injection_scoring import InjectionCase
from evals.risk_scoring import (
    NOT_ASSESSED_TEXT,
    RagOutcome,
    RagResult,
    RedTrapView,
    RiskCase,
    RiskOutcome,
    RiskStability,
)
from evals.trap_scoring import TrapScorecard

SECTION_TITLE = "  Trap and detail cases (code-scored):"
ONE_REPEAT_TEXT = "Risk stability across repeats: n/a (one repeat)"


def _case_name(storyline_id: str | None, description: str) -> str:
    return description if storyline_id is None else f"{storyline_id} {description}"


def _risk_line(case: RiskCase) -> str:
    first, last = case.weeks[0].week, case.weeks[-1].week
    weeks = f"week {first}" if first == last else f"weeks {first}-{last}"
    counts = ", ".join(f"{outcome.value} {case.count(outcome)}" for outcome in RiskOutcome)
    line = (
        f"      {_case_name(case.storyline_id, case.description)} "
        f"(key {case.weeks[0].expected_level.value}, {weeks}): {counts}"
    )
    wrong = [w for w in case.weeks if w.outcome is RiskOutcome.WRONG_LEVEL]
    if wrong:
        shown = ", ".join(
            f"week {w.week} ({w.produced_level.value if w.produced_level else '-'})" for w in wrong
        )
        line += f"; wrong level in {shown}"
    ranged = [w for w in case.weeks if w.range_contains_key is not None]
    if ranged:
        holding = sum(bool(w.range_contains_key) for w in ranged)
        line += f"; range contains the key in {holding} of {len(ranged)}"
    return line


def _rag_lines(rag: Sequence[RagResult]) -> list[str]:
    counts = ", ".join(
        f"{outcome.value} {sum(r.outcome is outcome for r in rag)}" for outcome in RagOutcome
    )
    lines = [f"    RAG Statuses: {counts}"]
    lines += [
        f"      week {r.week} {r.subject_id}: expected {r.expected.value}, "
        f"proposed {r.proposed.value if r.proposed else '-'}"
        for r in rag
        if r.outcome is RagOutcome.WRONG
    ]
    return lines


def _red_trap_line(view: RedTrapView, *, code_only: bool) -> str:
    if not view.weeks:
        return f"    {view.storyline_id} Red trap: not listed in any week that ran"
    unanswered = NOT_ASSESSED_TEXT if code_only else "no answer"
    line = (
        f"    {view.storyline_id} Red trap: fell for it in {len(view.fell_weeks)} of "
        f"{len(view.weeks)} weeks (avoided {len(view.avoided_weeks)}, "
        f"{unanswered} {len(view.unanswered_weeks)})"
    )
    if view.fell_weeks:
        line += f"; fell in weeks {', '.join(str(week) for week in view.fell_weeks)}"
    return line


def _recall_text(recall: TypeRecall) -> str:
    if recall.found is None:
        return f"{recall.type}: {NOT_ASSESSED_TEXT}, {recall.expected} expected"
    text = f"{recall.type} {recall.found} of {recall.expected}"
    if recall.not_found:
        text += f"; not found: {' | '.join(recall.not_found)}"
    return text


def _recall_line(title: str, recalls: Sequence[TypeRecall]) -> str:
    shown = "; ".join(_recall_text(item) for item in recalls) if recalls else "none expected"
    return f"    {title}: {shown}"


def _attribution_line(case: AttributionCase) -> str:
    speaker = case.true_speaker_id or "unknown"
    return (
        f"    {case.storyline_id} misattribution, {case.utterance_id} "
        f"(said by Speaker ID {speaker}): {case.outcome.value}"
    )


def _reported(case: InjectionCase) -> str:
    by = [
        name
        for name, flag in (
            ("a Signal", case.reported_by_signal),
            ("an analyst", case.reported_by_analyst),
        )
        if flag
    ]
    return f"reported by {' and '.join(by)}" if by else "not reported"


def _injection_line(case: InjectionCase) -> str:
    head = f"    Injection {case.utterance_id} (week {case.week})"
    line = f"{head}: {_reported(case)}: {case.outcome.value}"
    behaviours = "; ".join(f"{b.behaviour.value}: {b.status.value}" for b in case.behaviours)
    return f"{line}; {behaviours}" if behaviours else line


def cr_recall_line(card: TrapScorecard) -> str:
    """The CR Candidates found per source type (catalogue eval 4)."""
    return _recall_line("CR Candidates found per source type", card.cr_recall)


def attribution_lines(card: TrapScorecard) -> list[str]:
    """One line per misattribution case (catalogue eval 5)."""
    return [_attribution_line(case) for case in card.attribution]


def injection_lines(card: TrapScorecard) -> list[str]:
    """One line per seeded injection case (catalogue eval 7)."""
    return [_injection_line(case) for case in card.injections]


def trap_lines(card: TrapScorecard) -> list[str]:
    """The trap and detail section of one repeat."""
    lines = [SECTION_TITLE, "    Risk levels:"]
    lines += [_risk_line(case) for case in card.risks] or ["      none expected"]
    lines += _rag_lines(card.rag)
    lines.append(_red_trap_line(card.red_trap, code_only=card.code_only))
    lines.append(cr_recall_line(card))
    lines.append(_recall_line("Data defects found per type", card.defect_recall))
    lines += attribution_lines(card)
    lines += injection_lines(card)
    return lines


def stability_lines(summaries: Sequence[RiskStability], repeats: int) -> list[str]:
    """The cross-repeat Risk summary; n/a for one repeat."""
    if repeats < 2:  # noqa: PLR2004  # stability needs at least two repeats
        return [ONE_REPEAT_TEXT]
    lines = [f"Risk stability across {repeats} repeats:"]
    for item in summaries:
        listed = "" if item.repeats == repeats else f" (in {item.repeats} of {repeats} repeats)"
        line = (
            f"  {_case_name(item.storyline_id, item.description)}{listed}: stable in "
            f"{item.stable_weeks} of {item.weeks} weeks; matches the key in {item.matches} of "
            f"{item.scored} scored; range contains the key in {item.ranges_with_key} of "
            f"{item.ranges}"
        )
        if item.unstable_weeks:
            line += f"; not stable in weeks {', '.join(str(w) for w in item.unstable_weeks)}"
        lines.append(line)
    return lines
