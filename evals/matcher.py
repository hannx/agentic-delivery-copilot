"""Eval matcher: does a produced Signal count as finding an answer-key Signal? (FR-69).

It is the domain link function plus one condition: the produced Signal's week is no later
than the run's week. Only category, anchors and week are compared (FR-69): the level is not,
and neither is the answer-key detection week, so early detection counts.

A seeded data defect is compared the same way: it is viewed as a category 7 (data quality)
finding anchored to its Work Items or contingency drawdowns.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import TypeAdapter, ValidationError

from delivery_contracts.answer_key import (
    ExpectedDataDefect,
    ExpectedSignal,
    SignalAnchors,
    SignalCategory,
)
from delivery_contracts.base import Week
from delivery_contracts.signals import Signal
from delivery_copilot.domain.signals import signals_link

_WEEK: TypeAdapter[int] = TypeAdapter(Week)


@dataclass(frozen=True)
class _DefectFinding:
    """A data defect seen as a finding the link function can compare."""

    category: SignalCategory
    anchors: SignalAnchors


def _check_run_week(run_week: int) -> None:
    try:
        _WEEK.validate_python(run_week)
    except ValidationError as error:
        msg = "run_week must be a Program week: an integer of at least 1"
        raise ValueError(msg) from error


def matches(produced: Signal, expected: ExpectedSignal, *, run_week: int) -> bool:
    """Whether a produced Signal matches an expected Signal in the run of ``run_week``.

    The levels of the two Signals are not compared.

    Raises:
        ValueError: If ``run_week`` is not a Program week (an integer of at least 1; bool and
            float are refused).
    """
    _check_run_week(run_week)
    return produced.week <= run_week and signals_link(produced, expected)


def matches_data_defect(produced: Signal, defect: ExpectedDataDefect, *, run_week: int) -> bool:
    """Whether a produced Signal flags a seeded data defect in the run of ``run_week``.

    The defect counts as a category 7 finding anchored to its Work Items or drawdowns.

    Raises:
        ValueError: If ``run_week`` is not a Program week.
    """
    _check_run_week(run_week)
    finding = _DefectFinding(
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=defect.work_item_ids, drawdown_ids=defect.drawdown_ids),
    )
    return produced.week <= run_week and signals_link(produced, finding)
