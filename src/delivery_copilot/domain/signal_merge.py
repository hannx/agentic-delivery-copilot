"""Merge the run's Signals across sources into one list, with the one link function (AD-6).

Code and each analyst raise Signals on their own; the same finding can come from two of
them (a Risk on the Dependency a code Signal already names). Sources are merged in the fixed
order code, risk, finance, scope. A Signal of a later source merges into the earlier merged
Signal it links to best (``signals_link``; identical anchors first, then the most shared
specific anchors, then the earliest), as long as that merged Signal does not already hold a
Signal of the same source, so within one source nothing merges. The lead (the first member)
keeps its text; anchors and Citations are unions, lead first; the level is the highest of the
members. Merging happens before the Signals are continued across weeks, which assigns every
``signal_id`` once.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from delivery_contracts.answer_key import RiskLevel
from delivery_contracts.signals import Signal
from delivery_copilot.domain.history import link_preference, merged_anchors
from delivery_copilot.domain.signals import signals_link


class SignalSource(StrEnum):
    """Who raised a Signal: code, or one of the analysts; the order is the merge order."""

    CODE = "code"
    RISK = "risk"
    FINANCE = "finance"
    SCOPE = "scope"


SOURCE_LABELS: Final[Mapping[SignalSource, str]] = {
    SignalSource.CODE: "Code",
    SignalSource.RISK: "Risk Analyst",
    SignalSource.FINANCE: "Finance Analyst",
    SignalSource.SCOPE: "Scope Analyst",
}
"""How the Run Report names who raised a Signal."""
_LEVELS: Final = tuple(RiskLevel)


@dataclass(frozen=True)
class SignalMember:
    """One Signal as a source raised it, before the merge."""

    source: SignalSource
    signal: Signal


@dataclass(frozen=True)
class MergedSignal:
    """A Signal of the run after the merge, and the Signals it was made of (lead first)."""

    signal: Signal
    members: tuple[SignalMember, ...]

    @property
    def sources(self) -> tuple[SignalSource, ...]:
        """Who raised it, in merge order."""
        return tuple(member.source for member in self.members)


def _absorb(merged: MergedSignal, member: SignalMember) -> MergedSignal:
    lead = merged.signal
    joining = member.signal
    level = max(lead.level, joining.level, key=_LEVELS.index)
    signal = lead.model_copy(
        update={
            "anchors": merged_anchors(lead.anchors, joining.anchors),
            "citations": tuple(dict.fromkeys((*lead.citations, *joining.citations))),
            "level": level,
        }
    )
    return MergedSignal(signal=signal, members=(*merged.members, member))


def _best(signal: Signal, source: SignalSource, candidates: Sequence[MergedSignal]) -> int | None:
    ranked = [
        (link_preference(signal, merged.signal), index)
        for index, merged in enumerate(candidates)
        if source not in merged.sources and signals_link(signal, merged.signal)
    ]
    return min(ranked)[1] if ranked else None


def merge_signals(groups: Mapping[SignalSource, Sequence[Signal]]) -> tuple[MergedSignal, ...]:
    """Merge each source's Signals, in source order, into one list of merged Signals.

    A Signal that merges with no earlier one is a merged Signal of its own, in the order the
    sources and their Signals come.
    """
    merged: list[MergedSignal] = []
    for source in SignalSource:
        earlier = len(merged)
        for signal in groups.get(source, ()):
            member = SignalMember(source, signal)
            index = _best(signal, source, merged[:earlier])
            if index is None:
                merged.append(MergedSignal(signal=signal, members=(member,)))
            else:
                merged[index] = _absorb(merged[index], member)
    return tuple(merged)
