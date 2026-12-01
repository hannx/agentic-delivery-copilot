"""Score an eval: detection lead time per storyline, Signal precision and recall (FR-49, FR-50).

Produced Signals of run week ``w`` are compared with the answer-key Signals of week ``w``,
only through the eval matcher (the one link function, AD-6). A storyline's first raised week
is the earliest eval week in which any of its answer-key Signals of that week is matched.

A produced Signal that matches no answer-key Signal but flags a data defect of its week
(``matches_data_defect``) is not a false positive: it leaves the Signal precision denominator
and counts towards the data defects found, which are scored apart. Signal recall is unchanged.
Everything here is plain counting: no I/O and no model.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from decimal import Decimal
from enum import StrEnum

from delivery_contracts.answer_key import (
    AnswerKey,
    ExpectedDataDefect,
    ExpectedSignal,
    Storyline,
    WeeklyAnswerKey,
)
from delivery_contracts.base import ContractModel
from delivery_contracts.signals import Signal
from evals.matcher import matches, matches_data_defect
from evals.settings import Thresholds


class StorylineStatus(StrEnum):
    """How a storyline did against its detection week."""

    ON_TIME = "on time"
    """Raised in or before its detection week."""
    LATE = "late"
    """Raised only after its detection week."""
    MISSED = "missed"
    """Not raised, though its detection week is within the eval weeks."""
    NOT_DUE = "not due"
    """Not raised, and its detection week is after the last eval week."""
    NOT_COVERED = "not covered"
    """Its detection week is before the first eval week, so lead time cannot be judged."""


COUNTED_STATUSES = frozenset(
    {StorylineStatus.ON_TIME, StorylineStatus.LATE, StorylineStatus.MISSED}
)
"""Statuses that count in "N of M on time"; not due and not covered are only shown."""


class StorylineOutcome(ContractModel):
    """One storyline's detection lead time."""

    storyline_id: str
    name: str
    detection_week: int
    first_raised_week: int | None
    status: StorylineStatus
    weeks_early: int | None
    """Detection week minus first raised week, for an on-time storyline; else None."""


class FalsePositive(ContractModel):
    """A produced Signal that matched no answer-key Signal of its run week."""

    week: int
    signal: Signal


class Miss(ContractModel):
    """An answer-key Signal of a week that no produced Signal of that week matched."""

    week: int
    expected: ExpectedSignal


class DefectMiss(ContractModel):
    """An answer-key data defect of a week that no produced Signal of that week flagged."""

    week: int
    expected: ExpectedDataDefect


class Scorecard(ContractModel):
    """The scores of one repeat of an eval over ``first_week`` to ``last_week``."""

    first_week: int
    last_week: int
    storylines: tuple[StorylineOutcome, ...]
    on_time_count: int
    counted_storylines: int
    produced_count: int
    matched_produced_count: int
    expected_count: int
    matched_expected_count: int
    defect_matched_count: int = 0
    """Produced Signals that matched no expected Signal but flagged a data defect.

    The four data-defect fields default to zero and empty, so result files written before
    data-defect scoring still load (their spend stays in the cost history).
    """
    precision: Decimal | None
    """Matched produced / (produced - defect matched); None when that is zero."""
    recall: Decimal | None
    """Found expected / expected; None when nothing was expected."""
    false_positives: tuple[FalsePositive, ...]
    misses: tuple[Miss, ...]
    expected_defect_count: int = 0
    found_defect_count: int = 0
    defect_misses: tuple[DefectMiss, ...] = ()
    thresholds: Thresholds


def _rate(numerator: int, denominator: int) -> Decimal | None:
    if denominator == 0:
        return None
    return Decimal(numerator) / Decimal(denominator)


def _is_matched(produced: Signal, expected: Sequence[ExpectedSignal], week: int) -> bool:
    return any(matches(produced, item, run_week=week) for item in expected)


def _is_found(expected: ExpectedSignal, produced: Sequence[Signal], week: int) -> bool:
    return any(matches(item, expected, run_week=week) for item in produced)


def _flags_defect(produced: Signal, defects: Sequence[ExpectedDataDefect], week: int) -> bool:
    return any(matches_data_defect(produced, item, run_week=week) for item in defects)


def _is_defect_found(defect: ExpectedDataDefect, produced: Sequence[Signal], week: int) -> bool:
    return any(matches_data_defect(item, defect, run_week=week) for item in produced)


@dataclass
class _Tally:
    """Running counts and lists over the eval weeks."""

    produced_count: int = 0
    expected_count: int = 0
    defect_matched_count: int = 0
    expected_defect_count: int = 0
    false_positives: list[FalsePositive] = field(default_factory=list)
    misses: list[Miss] = field(default_factory=list)
    defect_misses: list[DefectMiss] = field(default_factory=list)

    def add_week(self, week: int, made: Sequence[Signal], key: WeeklyAnswerKey) -> None:
        """Score one run week's produced Signals against that week's answer key."""
        self.produced_count += len(made)
        self.expected_count += len(key.signals)
        self.expected_defect_count += len(key.data_defects)
        for item in made:
            if _is_matched(item, key.signals, week):
                continue
            if _flags_defect(item, key.data_defects, week):
                self.defect_matched_count += 1
            else:
                self.false_positives.append(FalsePositive(week=week, signal=item))
        self.misses += [
            Miss(week=week, expected=item)
            for item in key.signals
            if not _is_found(item, made, week)
        ]
        self.defect_misses += [
            DefectMiss(week=week, expected=item)
            for item in key.data_defects
            if not _is_defect_found(item, made, week)
        ]


def _first_raised(
    storyline_id: str,
    weeks: range,
    produced: Mapping[int, Sequence[Signal]],
    expected: Mapping[int, Sequence[ExpectedSignal]],
) -> int | None:
    for week in weeks:
        own = [item for item in expected[week] if item.storyline_id == storyline_id]
        if any(_is_found(item, produced.get(week, ()), week) for item in own):
            return week
    return None


def _status(storyline: Storyline, first_raised: int | None, weeks: range) -> StorylineStatus:
    detection = storyline.detection_week
    if detection < weeks.start:
        return StorylineStatus.NOT_COVERED
    if first_raised is not None:
        return StorylineStatus.ON_TIME if first_raised <= detection else StorylineStatus.LATE
    if detection > weeks[-1]:
        return StorylineStatus.NOT_DUE
    return StorylineStatus.MISSED


def _outcome(
    storyline: Storyline,
    weeks: range,
    produced: Mapping[int, Sequence[Signal]],
    expected: Mapping[int, Sequence[ExpectedSignal]],
) -> StorylineOutcome:
    first = _first_raised(storyline.storyline_id, weeks, produced, expected)
    status = _status(storyline, first, weeks)
    early = (
        storyline.detection_week - first
        if status is StorylineStatus.ON_TIME and first is not None
        else None
    )
    return StorylineOutcome(
        storyline_id=storyline.storyline_id,
        name=storyline.name,
        detection_week=storyline.detection_week,
        first_raised_week=first,
        status=status,
        weeks_early=early,
    )


def _keys_by_week(key: AnswerKey, weeks: range) -> dict[int, WeeklyAnswerKey]:
    by_week = {weekly.week: weekly for weekly in key.weeks}
    for week in weeks:
        if week not in by_week:
            msg = f"week {week} is not in the answer key"
            raise ValueError(msg)
    return {week: by_week[week] for week in weeks}


def score_eval(
    produced: Mapping[int, Sequence[Signal]],
    key: AnswerKey,
    weeks: range,
    thresholds: Thresholds,
) -> Scorecard:
    """Score the Signals produced in each run week of ``weeks`` against the answer key.

    A week missing from ``produced`` counts as a run that raised no Signals.

    Raises:
        ValueError: If ``weeks`` is empty or holds a week the answer key does not have.
    """
    if not weeks:
        msg = "the eval weeks must not be empty"
        raise ValueError(msg)
    keys = _keys_by_week(key, weeks)
    tally = _Tally()
    for week in weeks:
        tally.add_week(week, produced.get(week, ()), keys[week])
    expected = {week: weekly.signals for week, weekly in keys.items()}
    outcomes = tuple(_outcome(item, weeks, produced, expected) for item in key.storylines)
    scored = tally.produced_count - tally.defect_matched_count
    matched_produced = scored - len(tally.false_positives)
    matched_expected = tally.expected_count - len(tally.misses)
    return Scorecard(
        first_week=weeks.start,
        last_week=weeks[-1],
        storylines=outcomes,
        on_time_count=sum(item.status is StorylineStatus.ON_TIME for item in outcomes),
        counted_storylines=sum(item.status in COUNTED_STATUSES for item in outcomes),
        produced_count=tally.produced_count,
        matched_produced_count=matched_produced,
        expected_count=tally.expected_count,
        matched_expected_count=matched_expected,
        defect_matched_count=tally.defect_matched_count,
        precision=_rate(matched_produced, scored),
        recall=_rate(matched_expected, tally.expected_count),
        false_positives=tuple(tally.false_positives),
        misses=tuple(tally.misses),
        expected_defect_count=tally.expected_defect_count,
        found_defect_count=tally.expected_defect_count - len(tally.defect_misses),
        defect_misses=tuple(tally.defect_misses),
        thresholds=thresholds,
    )
