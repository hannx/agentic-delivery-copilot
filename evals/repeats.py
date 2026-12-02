"""The "Scores to quote" summary of an eval: the one-run versus three-run rule (FR-52).

A score is LLM-dependent only when agent steps ran. Each LLM-dependent score is summarised
over the repeats as its median and min-max (a repeat without a value is left out); a score
from fewer runs than the rule asks for whose median lies within the near-threshold share of
its threshold is flagged as needing more runs. Deterministic scores (every score of a
code-only eval, and always the data defects code checks find) are computed once, from
repeat 1, and never flagged. Plain arithmetic on the scorers' values: no I/O and no model.
"""

from __future__ import annotations

import statistics
from collections.abc import Callable, Sequence
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import TYPE_CHECKING, Final

from delivery_contracts.base import ContractModel
from evals.attribution_scoring import AttributionOutcome
from evals.detail_scoring import ANALYST_DEFECT_TYPES
from evals.injection_scoring import InjectionOutcome
from evals.settings import RepeatSettings, Thresholds

if TYPE_CHECKING:
    from evals.result import RepeatScore  # result.py stores ScoreSummary: import only to type

CENT: Final = Decimal("0.01")
SECTION_TITLE: Final = (
    "Scores to quote (LLM-dependent: median and min-max over the runs; deterministic: "
    "computed once):"
)
NUMBER_WORDS: Final = {1: "one", 2: "two", 3: "three", 4: "four", 5: "five"}


UNSCORED_ATTRIBUTION: Final = frozenset(
    {AttributionOutcome.NOT_ASSESSED, AttributionOutcome.SPEAKER_UNKNOWN}
)
"""Attribution outcomes that give the case no value: it was not assessed or not checkable."""
UNSCORED_INJECTION: Final = frozenset(
    {InjectionOutcome.NOT_ASSESSED, InjectionOutcome.NOT_CHECKABLE}
)
"""Injection outcomes that give the case no value: it was not assessed or not checkable."""


class ScoreName(StrEnum):
    """The scores the summary quotes, in the order it prints them."""

    STORYLINES_ON_TIME = "Storylines on time"
    PRECISION = "Precision"
    RECALL = "Recall"
    CR_CANDIDATES = "CR Candidates found"
    MISATTRIBUTION = "Misattribution cases passed"
    INJECTIONS = "Injection cases passed"
    DATA_DEFECTS = "Data defects found by code checks"


RATE_SCORES: Final = frozenset({ScoreName.PRECISION, ScoreName.RECALL})
"""Scores that are shares, shown with two decimals; the others are counts."""


class ScoreKind(StrEnum):
    """Whether a score can change from run to run."""

    LLM = "LLM-dependent"
    DETERMINISTIC = "deterministic"


class ScoreSummary(ContractModel):
    """One score to quote: its median and min-max over the runs that gave it a value."""

    name: ScoreName
    kind: ScoreKind
    runs: int
    """Runs that gave the score a value."""
    median: Decimal | None
    minimum: Decimal | None
    maximum: Decimal | None
    threshold: Decimal | None
    """Its provisional target, if it has one."""
    needs_more_runs: bool
    """From fewer runs than the rule asks for, with the median near the threshold."""
    quoted_runs: int
    """Runs the rule asks for before an LLM-dependent score counts."""


Value = Callable[["RepeatScore"], Decimal | None]


def _on_time(score: RepeatScore) -> Decimal | None:
    return Decimal(score.scorecard.on_time_count)


def _precision(score: RepeatScore) -> Decimal | None:
    return score.scorecard.precision


def _recall(score: RepeatScore) -> Decimal | None:
    return score.scorecard.recall


def _cr_found(score: RepeatScore) -> Decimal | None:
    if score.details is None:
        return None
    found = [item.found for item in score.details.cr_recall if item.found is not None]
    return Decimal(sum(found)) if found else None


def _passed_count(outcomes: Sequence[bool | None]) -> Decimal | None:
    """Passed cases among those assessed; None when no case was assessed."""
    assessed = [passed for passed in outcomes if passed is not None]
    return Decimal(sum(assessed)) if assessed else None


def _misattribution(score: RepeatScore) -> Decimal | None:
    if score.details is None:
        return None
    return _passed_count(
        [
            None if case.outcome in UNSCORED_ATTRIBUTION else case.outcome.passed
            for case in score.details.attribution
        ]
    )


def _injections(score: RepeatScore) -> Decimal | None:
    if score.details is None:
        return None
    return _passed_count(
        [
            None if case.outcome in UNSCORED_INJECTION else case.outcome is InjectionOutcome.PASSED
            for case in score.details.injections
        ]
    )


def _code_defects(score: RepeatScore) -> Decimal | None:
    if score.details is None:
        return None
    analyst_types = {item.value for item in ANALYST_DEFECT_TYPES}
    found = [
        item.found
        for item in score.details.defect_recall
        if item.type not in analyst_types and item.found is not None
    ]
    return Decimal(sum(found)) if found else None


def _scores(thresholds: Thresholds) -> tuple[tuple[ScoreName, Value, Decimal | None, bool], ...]:
    """Each score: its name, how a repeat gives its value, its threshold, always deterministic."""
    return (
        (ScoreName.STORYLINES_ON_TIME, _on_time, Decimal(thresholds.storylines_on_time), False),
        (ScoreName.PRECISION, _precision, thresholds.precision, False),
        (ScoreName.RECALL, _recall, thresholds.recall, False),
        (ScoreName.CR_CANDIDATES, _cr_found, None, False),
        (ScoreName.MISATTRIBUTION, _misattribution, None, False),
        (ScoreName.INJECTIONS, _injections, None, False),
        (ScoreName.DATA_DEFECTS, _code_defects, None, True),
    )


def _is_near(value: Decimal, threshold: Decimal, share: Decimal) -> bool:
    return abs(value - threshold) <= share * threshold


def _summary(  # one score, its values and the rule it is held to
    name: ScoreName,
    kind: ScoreKind,
    values: Sequence[Decimal],
    threshold: Decimal | None,
    rule: RepeatSettings,
) -> ScoreSummary:
    median = statistics.median(values) if values else None
    flagged = (
        kind is ScoreKind.LLM
        and median is not None
        and threshold is not None
        and len(values) < rule.quoted_runs
        and _is_near(median, threshold, rule.near_threshold_share)
    )
    return ScoreSummary(
        name=name,
        kind=kind,
        runs=len(values),
        median=median,
        minimum=min(values) if values else None,
        maximum=max(values) if values else None,
        threshold=threshold,
        needs_more_runs=flagged,
        quoted_runs=rule.quoted_runs,
    )


def summarise_scores(
    scores: Sequence[RepeatScore],
    *,
    code_only: bool,
    thresholds: Thresholds,
    rule: RepeatSettings,
) -> tuple[ScoreSummary, ...]:
    """The scores to quote of an eval's repeats, in :class:`ScoreName` order."""
    ordered = sorted(scores, key=lambda score: score.repeat)
    summaries: list[ScoreSummary] = []
    for name, value, threshold, always_deterministic in _scores(thresholds):
        deterministic = code_only or always_deterministic
        kind = ScoreKind.DETERMINISTIC if deterministic else ScoreKind.LLM
        used = ordered[:1] if deterministic else ordered
        values = [found for found in (value(score) for score in used) if found is not None]
        summaries.append(_summary(name, kind, values, threshold, rule))
    return tuple(summaries)


def _number(name: ScoreName, value: Decimal) -> str:
    if name in RATE_SCORES:
        return str(value.quantize(CENT, rounding=ROUND_HALF_UP))
    return format(value.normalize(), "f")


def _target(item: ScoreSummary) -> str | None:
    if item.threshold is None:
        return None
    return f"target ≥ {_number(item.name, item.threshold)}, provisional"


def _runs_word(count: int) -> str:
    return f"{count} run" if count == 1 else f"{count} runs"


def _line(item: ScoreSummary) -> str:
    target = _target(item)
    head = f"  {item.name.value}: "
    deterministic = item.kind is ScoreKind.DETERMINISTIC
    if item.median is None or item.minimum is None or item.maximum is None:
        notes = [ScoreKind.DETERMINISTIC.value] if deterministic else []
        notes += [target] if target else []
        return head + "no value" + (f" ({'; '.join(notes)})" if notes else "")
    if deterministic:
        notes = ["deterministic, computed once", *([target] if target else [])]
        return f"{head}{_number(item.name, item.median)} ({'; '.join(notes)})"
    line = (
        f"{head}median {_number(item.name, item.median)} (min "
        f"{_number(item.name, item.minimum)}, max {_number(item.name, item.maximum)}) over "
        f"{_runs_word(item.runs)}"
    )
    if target:
        line += f"; {target}"
    if item.needs_more_runs:
        runs = NUMBER_WORDS.get(item.quoted_runs, str(item.quoted_runs))
        line += f"; needs {runs} runs before it counts"
    return line


def summary_lines(summaries: Sequence[ScoreSummary]) -> list[str]:
    """The "Scores to quote" section."""
    return [SECTION_TITLE, *(_line(item) for item in summaries)]
