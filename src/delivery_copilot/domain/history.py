"""Run history: Signal continuity and trends against the previous final week (FR-73, AD-6).

A Signal keeps its ID across weeks. The current run's Signals are matched, with the one link
function ``signals_link``, against the Signals still open in the previous final week: a
matched Signal keeps the old ``signal_id`` and is ``ongoing``; an unmatched one is ``new`` and
numbered ``SIG-<week>-<n>``, counting only new Signals; an open Signal nobody matched is
``closed``. The week in a Signal ID is the week it was first detected.

Trends compare the key figures (Margin vs Plan, burn and EVM) with the previous final week.
Values stay unrounded ``Decimal``: a renderer rounds them once, through the fact formatters.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from typing import Final, Literal

from delivery_contracts.answer_key import SignalAnchors
from delivery_contracts.facts import Fact, FactUnit, fact_id
from delivery_contracts.program_config import WorkstreamConfig
from delivery_contracts.signals import Signal
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.domain.signals import (
    SPECIFIC_ANCHOR_FIELDS,
    assign_signal_id,
    signals_link,
)

PROGRAM_SCOPE: Final = ("program",)
WEEK_PART: Final = slice(4, 7)
"""Where the week sits in a Signal ID ``SIG-<week>-<ordinal>``."""

PROGRAM_TRENDS: Final = (
    ("Margin vs Plan", "margin_vs_plan"),
    ("Forecast margin", "forecast_margin"),
    ("Burn vs plan", "burn_vs_plan"),
    ("Planned Value to date (PV)", "planned_value"),
    ("Earned Value (EV)", "earned_value"),
    ("Actual Cost (AC)", "actual_cost"),
    ("Forecast at completion (EAC)", "eac"),
    ("Cost Variance (CV)", "cost_variance"),
    ("Schedule Variance (SV)", "schedule_variance"),
    ("Cost Performance Index (CPI)", "cpi"),
    ("Schedule Performance Index (SPI)", "spi"),
    ("Estimate to complete (ETC)", "etc"),
    ("Earned Schedule (ES), weeks", "earned_schedule"),
    ("Schedule Variance in time (SV(t))", "schedule_variance_time"),
    ("Schedule Performance Index in time (SPI(t))", "spi_time"),
)
"""Program-level trend rows, in page order: label and fact namespace."""
WORKSTREAM_TREND: Final = ("Burn vs plan", "burn_vs_plan")
"""The trend row shown for each Workstream after the Program rows."""


class SignalStatus(StrEnum):
    """Where a Signal stands against the previous final week."""

    NEW = "new"
    ONGOING = "ongoing"
    CLOSED = "closed"


@dataclass(frozen=True)
class TrackedSignal:
    """A Signal of a run with its status; a closed one is the old Signal as last raised."""

    signal: Signal
    status: SignalStatus


@dataclass(frozen=True)
class KeyFigure:
    """A fact's exact value as stored with a run, for trends."""

    fact_id: str
    value: Decimal
    unit: FactUnit
    currency: str | None

    @classmethod
    def from_fact(cls, fact: Fact) -> KeyFigure:
        """The stored figure of ``fact``."""
        return cls(fact.fact_id, fact.value, fact.unit, fact.currency)


def key_figures(facts: Iterable[Fact]) -> tuple[KeyFigure, ...]:
    """Every fact as a stored figure, in the given order."""
    return tuple(KeyFigure.from_fact(fact) for fact in facts)


@dataclass(frozen=True)
class PreviousWeek:
    """The previous final week of a run: its run, its Signals with status and its figures."""

    run_id: str
    week: int
    signals: tuple[TrackedSignal, ...]
    figures: tuple[KeyFigure, ...]

    def open_signals(self) -> tuple[Signal, ...]:
        """The Signals of that week that are not closed."""
        return tuple(t.signal for t in self.signals if t.status is not SignalStatus.CLOSED)


@dataclass(frozen=True)
class RunHistory:
    """A run against its previous final week: that week (if any) and its Signals with status.

    ``signals`` holds this run's Signals in order (new or ongoing), then the closed ones.
    """

    previous: PreviousWeek | None = None
    signals: tuple[TrackedSignal, ...] = ()

    @property
    def current_signals(self) -> tuple[Signal, ...]:
        """This run's Signals with their continued IDs: every one that is not closed."""
        return tuple(t.signal for t in self.signals if t.status is not SignalStatus.CLOSED)


@dataclass(frozen=True)
class StoredRun:
    """A run as recorded in the Program's state: record, comparison, Signals, figures.

    Attributes:
        record: The run record.
        previous_run_id: The previous final run the run was compared with, if any.
        signals: Its Signals with status, closed ones included.
        figures: Every fact of the run, exact.
        finalised_at: When the run was finalised; None while it is in review.
        facts: Every fact of the run in full (sources, audience, derived-from): its registry.
    """

    record: RunRecord
    previous_run_id: str | None
    signals: tuple[TrackedSignal, ...]
    figures: tuple[KeyFigure, ...]
    finalised_at: datetime | None = None
    facts: tuple[Fact, ...] = ()

    @property
    def status(self) -> Literal["review", "final"]:
        """``final`` once the run has been finalised, else ``review``."""
        return "review" if self.finalised_at is None else "final"


def detection_week(signal_id: str) -> int:
    """The week a Signal was first detected: the week part of its ID."""
    return int(signal_id[WEEK_PART])


def _specific(signal: Signal) -> set[tuple[str, str]]:
    return {
        (name, anchor_id)
        for name in SPECIFIC_ANCHOR_FIELDS
        for anchor_id in getattr(signal.anchors, name)
    }


def link_preference(current: Signal, other: Signal) -> tuple[bool, int]:
    """Lower is better: identical anchors first, then the most shared specific anchors."""
    shared = len(_specific(current) & _specific(other))
    return (current.anchors != other.anchors, -shared)


def _match_key(current: Signal, old: Signal) -> tuple[bool, int, str]:
    """Lower is better: identical anchors, then most shared specific anchors, then lowest ID."""
    return (*link_preference(current, old), old.signal_id)


def merged_anchors(first: SignalAnchors, second: SignalAnchors) -> SignalAnchors:
    """The union of two anchor sets, each ID once, ``first``'s IDs first."""
    fields = {
        name: tuple(dict.fromkeys((*getattr(first, name), *getattr(second, name))))
        for name in SignalAnchors.model_fields
    }
    return SignalAnchors(**fields)


def _continued(current: Signal, old: Signal) -> Signal:
    fields = {name: getattr(current, name) for name in Signal.model_fields}
    fields["signal_id"] = old.signal_id
    fields["anchors"] = merged_anchors(old.anchors, current.anchors)
    return Signal(**fields)


def _links(
    current: Sequence[Signal], open_signals: Sequence[Signal], *, first_claim: int = 0
) -> dict[int, Signal]:
    """Pair current Signals (by position) with open ones, best match first, each at most once.

    Positions below ``first_claim`` are paired before the rest.
    """
    pairs = sorted(
        (
            (position >= first_claim, _match_key(signal, old), position, old)
            for position, signal in enumerate(current)
            for old in open_signals
            if signals_link(signal, old)
        ),
        key=lambda pair: (pair[0], pair[1], pair[2]),
    )
    links: dict[int, Signal] = {}
    claimed: set[str] = set()
    for _, _, position, old in pairs:
        if position not in links and old.signal_id not in claimed:
            links[position] = old
            claimed.add(old.signal_id)
    return links


def continue_signals(
    signals: Sequence[Signal], previous: PreviousWeek | None, *, first_claim: int = 0
) -> RunHistory:
    """Continue this run's Signals from the previous final week.

    The first ``first_claim`` Signals (code-led ones, after the run's merge) are paired with
    open Signals before the rest, so a code Signal keeps the ID the analysts saw.

    Each current Signal links to at most one open Signal and each open Signal to at most one
    current Signal; the best match is taken first (identical anchors, then most shared
    specific anchors, then the lowest old ``signal_id``, then the current Signal's order). A
    linked Signal keeps the old ID and takes the union of the anchors (old first); its text,
    Citations, level and week are this week's. Signals within one run are never merged.
    """
    open_signals = previous.open_signals() if previous is not None else ()
    links = _links(signals, open_signals, first_claim=first_claim)
    tracked: list[TrackedSignal] = []
    new_count = 0
    for position, signal in enumerate(signals):
        old = links.get(position)
        if old is not None:
            tracked.append(TrackedSignal(_continued(signal, old), SignalStatus.ONGOING))
        else:
            new_count += 1
            tracked.append(
                TrackedSignal(assign_signal_id(signal, ordinal=new_count), SignalStatus.NEW)
            )
    claimed = {old.signal_id for old in links.values()}
    closed = (
        TrackedSignal(old, SignalStatus.CLOSED)
        for old in open_signals
        if old.signal_id not in claimed
    )
    return RunHistory(previous=previous, signals=(*tracked, *closed))


@dataclass(frozen=True)
class TrendRow:
    """One key figure in the previous final week and now; None where it is not defined.

    ``unit`` and ``currency`` are those of the current figure, else of the previous one;
    ``previous_unit`` and ``previous_currency`` are the previous figure's own.
    """

    label: str
    fact_id: str
    unit: FactUnit | None
    currency: str | None
    previous: Decimal | None
    current: Decimal | None
    comparable: bool
    previous_unit: FactUnit | None = None
    previous_currency: str | None = None

    @property
    def change(self) -> Decimal | None:
        """Current minus previous, unrounded and signed; None unless both are comparable."""
        if self.previous is None or self.current is None or not self.comparable:
            return None
        return self.current - self.previous


def _row(
    label: str,
    identifier: str,
    previous: dict[str, KeyFigure],
    current: dict[str, KeyFigure],
) -> TrendRow:
    before = previous.get(identifier)
    now = current.get(identifier)
    shown = now or before
    return TrendRow(
        label=label,
        fact_id=identifier,
        unit=None if shown is None else shown.unit,
        currency=None if shown is None else shown.currency,
        previous=None if before is None else before.value,
        current=None if now is None else now.value,
        comparable=(
            before is not None
            and now is not None
            and (before.unit, before.currency) == (now.unit, now.currency)
        ),
        previous_unit=None if before is None else before.unit,
        previous_currency=None if before is None else before.currency,
    )


def trend_rows(
    previous: Sequence[KeyFigure],
    current: Sequence[KeyFigure],
    workstreams: Sequence[WorkstreamConfig],
) -> tuple[TrendRow, ...]:
    """The trend rows: Program key figures, then burn vs plan per Workstream, in page order."""
    before = {figure.fact_id: figure for figure in previous}
    now = {figure.fact_id: figure for figure in current}
    program = (
        _row(label, fact_id(namespace, *PROGRAM_SCOPE), before, now)
        for label, namespace in PROGRAM_TRENDS
    )
    label, namespace = WORKSTREAM_TREND
    per_workstream = (
        _row(
            f"{label}, {workstream.workstream_id} {workstream.name}",
            fact_id(namespace, "workstream", workstream.workstream_id),
            before,
            now,
        )
        for workstream in workstreams
    )
    return (*program, *per_workstream)
