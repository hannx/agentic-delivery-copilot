"""Run Report section: Signal status against the previous final week (FR-73, AD-6).

One row per Signal: this run's Signals (``new`` or ``ongoing``, with the ID they were first
given) and the Signals of the previous final week that were not raised again (``closed``).
The week in a Signal ID is the week it was first detected. The sections that explain each
Signal (Finance, EVM, Contingency, RAID, Data defects) list it under the same ID. The
Signals are the run's merged ones (code and analysts, Story 3.8); a note says when a compute
step or an analyst did not complete, so a Signal shown as closed may only lack its data.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.history import SignalStatus, TrackedSignal, detection_week
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec
from delivery_copilot.domain.run_signals import run_signals_of

ORDER: Final = 100
NO_PREVIOUS_TEXT: Final = "No previous final week: every Signal is new."
EMPTY_TEXT: Final = "No Signals: none raised this week and none open from the previous final week."
FAILURE_NOTE: Final = (
    "Some compute steps did not run this week (see their sections): a Signal shown as closed "
    "may only be missing its data."
)
ANALYST_NOTE: Final = (
    "Some analysts did not complete this week (see the missing-analysis notice): a Signal only "
    "they would raise is missing, and one shown as closed may only be missing its analysis."
)


@dataclass(frozen=True)
class SignalStatusRow:
    """One Signal with its status, category, level and the week it was first detected."""

    signal_id: str
    status: str
    category: str
    level: str
    description: str
    first_detected_week: int


def _row(tracked: TrackedSignal) -> SignalStatusRow:
    signal = tracked.signal
    category = signal.category.name.replace("_", " ").capitalize()
    return SignalStatusRow(
        signal_id=signal.signal_id,
        status=tracked.status.value,
        category=f"{signal.category.value} {category}",
        level=signal.level.value,
        description=signal.description,
        first_detected_week=detection_week(signal.signal_id),
    )


def _notes(inputs: ReportInputs) -> tuple[str, ...]:
    notes = []
    if inputs.computed.failures:
        notes.append(FAILURE_NOTE)
    if inputs.agents is not None and inputs.agents.incomplete_parts:
        notes.append(ANALYST_NOTE)
    return tuple(notes)


def _build(inputs: ReportInputs) -> SectionData:
    history = run_signals_of(inputs).history
    previous = history.previous
    comparison = (
        NO_PREVIOUS_TEXT
        if previous is None
        else f"Compared with final week {previous.week} (run {previous.run_id})."
    )
    statuses = [tracked.status for tracked in history.signals]
    return {
        "comparison": comparison,
        "rows": tuple(_row(tracked) for tracked in history.signals),
        "counts": tuple((status.value, statuses.count(status)) for status in SignalStatus),
        "notes": _notes(inputs),
        "empty_text": EMPTY_TEXT,
    }


SECTION: Final = SectionSpec(
    key="signal_status",
    title="Signal status",
    order=ORDER,
    datasets=(),
    build=_build,
)
"""The Signal status section, discovered by its module name."""
