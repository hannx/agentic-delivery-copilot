"""Run Report section: every Signal of the run by Signal Category (FR-11, AD-6).

One group per Signal Category, in category order, each listing the run's merged Signals
(:func:`run_signals_of`): Signal ID, status against the previous final week, level, who raised
it (code and the analysts whose Signals merged into it), description and Citations, and
whether an analyst said it responds to the DM's request (only for a run with a request,
which also names the responding Signals above the groups). A Signal resting on an analyst
statement the verification gate left unverified is marked with the reason (Story 3.9).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.history import SignalStatus
from delivery_copilot.domain.report_section_scope import citation_label
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec
from delivery_copilot.domain.run_signals import run_signals_of
from delivery_copilot.domain.signal_merge import SOURCE_LABELS, MergedSignal

KEY: Final = "signals"
ORDER: Final = 120
EMPTY_TEXT: Final = "No Signal was raised this week."
NO_RESPONSE_TEXT: Final = "No Signal was marked as responding to the request."
RESPONDS_PREFIX: Final = "Responds to the request: "


@dataclass(frozen=True)
class SignalRow:
    """One Signal of the run as the page shows it."""

    signal_id: str
    status: str
    level: str
    raised_by: str
    description: str
    citations: tuple[str, ...]
    responds: bool
    unverified: str | None = None


@dataclass(frozen=True)
class CategoryGroup:
    """The Signals of one Signal Category, in run order."""

    category: str
    rows: tuple[SignalRow, ...]


def _row(
    merged: MergedSignal,
    status: SignalStatus,
    responding: frozenset[str],
    unverified: Mapping[str, str],
) -> SignalRow:
    signal = merged.signal
    return SignalRow(
        signal_id=signal.signal_id,
        status=status.value,
        level=signal.level.value,
        raised_by=", ".join(SOURCE_LABELS[source] for source in dict.fromkeys(merged.sources)),
        description=signal.description,
        citations=tuple(citation_label(citation) for citation in signal.citations),
        responds=signal.signal_id in responding,
        unverified=unverified.get(signal.signal_id),
    )


def _build(inputs: ReportInputs) -> SectionData:
    signals = run_signals_of(inputs)
    statuses = {t.signal.signal_id: t.status for t in signals.history.signals}
    responding = frozenset(signals.responding_signal_ids)
    rows = [
        (
            m.signal.category,
            _row(m, statuses[m.signal.signal_id], responding, signals.unverified_signal_ids),
        )
        for m in signals.merged
    ]
    groups = tuple(
        CategoryGroup(
            category=f"{category.value} {category.name.replace('_', ' ').capitalize()}",
            rows=tuple(row for row_category, row in rows if row_category is category),
        )
        for category in sorted({category for category, _ in rows})
    )
    response_text = None
    if inputs.record.request is not None:
        ids = signals.responding_signal_ids
        response_text = f"{RESPONDS_PREFIX}{', '.join(ids)}." if ids else NO_RESPONSE_TEXT
    return {
        "groups": groups,
        "has_request": inputs.record.request is not None,
        "response_text": response_text,
        "empty_text": EMPTY_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY, title="Signals by Signal Category", order=ORDER, datasets=(), build=_build
)
"""The Signals by Signal Category section, discovered by its module name."""
