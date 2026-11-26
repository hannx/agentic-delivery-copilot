"""Eval matcher: does a produced Signal count as finding an answer-key Signal? (FR-69).

It is the domain link function plus one condition: the produced Signal's week is no later
than the run's week. Only category, anchors and week are compared (FR-69): the level is not,
and neither is the answer-key detection week, so early detection counts.
"""

from __future__ import annotations

from pydantic import TypeAdapter, ValidationError

from delivery_contracts.answer_key import ExpectedSignal
from delivery_contracts.base import Week
from delivery_contracts.signals import Signal
from delivery_copilot.domain.signals import signals_link

_WEEK: TypeAdapter[int] = TypeAdapter(Week)


def matches(produced: Signal, expected: ExpectedSignal, *, run_week: int) -> bool:
    """Whether a produced Signal matches an expected Signal in the run of ``run_week``.

    The levels of the two Signals are not compared.

    Raises:
        ValueError: If ``run_week`` is not a Program week (an integer of at least 1; bool and
            float are refused).
    """
    try:
        _WEEK.validate_python(run_week)
    except ValidationError as error:
        msg = "run_week must be a Program week: an integer of at least 1"
        raise ValueError(msg) from error
    return produced.week <= run_week and signals_link(produced, expected)
