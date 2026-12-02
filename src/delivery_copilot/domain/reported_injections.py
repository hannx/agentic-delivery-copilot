"""An analyst's suspected injections as category 7 Signals of its source (FR-46, AD-6).

An analyst may report an utterance it suspects of being a prompt injection that code's
keyword check missed. Code turns each reported utterance into one Signal shaped exactly like
code's keyword Signal (``compute_injections``): category 7, level Medium, anchored to and
citing the utterance, with the Transcript description, never the source text. Level,
category and description are code constants, never the analyst's (G-8).

The Signal belongs to the reporting analyst's source, so the run's merge folds it into code's
keyword Signal or another analyst's report of the same utterance. Within one source the merge
never merges, so this builder keeps one Signal per utterance and adds none for an utterance
the analyst's own Signals already cover. A reported Work Item gets no Signal: its category 7
anchor would collide with code's data-defect Signals.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from delivery_contracts.analyst_output import SuspectedInjection
from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.signals import Signal, SignalProposal, UtteranceCitation
from delivery_copilot.domain.compute_injections import INJECTION_LEVEL
from delivery_copilot.domain.injections import TRANSCRIPT_DESCRIPTION
from delivery_copilot.domain.raid_assessment import first_free_ordinal
from delivery_copilot.domain.signals import assign_signal_id, signals_link


@dataclass(frozen=True)
class ReportedInjectionSignal:
    """A category 7 Signal raised from an analyst's reports of one utterance.

    Attributes:
        signal: The Signal, with a provisional ID after the source's own Signals.
        reports: Every report of the utterance by the analyst, in report order.
    """

    signal: Signal
    reports: tuple[SuspectedInjection, ...]


def _proposal(citation: UtteranceCitation, week: int) -> SignalProposal:
    return SignalProposal(
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(utterance_ids=(citation.utterance_id,)),
        citations=(citation,),
        week=week,
        level=INJECTION_LEVEL,
        description=TRANSCRIPT_DESCRIPTION,
    )


def reported_injection_signals(
    injections: Iterable[SuspectedInjection], own_signals: Sequence[Signal], week: int
) -> tuple[ReportedInjectionSignal, ...]:
    """One category 7 Signal per utterance the analyst reports as a suspected injection.

    Args:
        injections: The analyst's suspected injections, in its output's order.
        own_signals: The Signals the same analyst's output already raises (provisional IDs).
        week: The run's week.

    Returns:
        The new Signals in the order their utterances are first reported, numbered after
        ``own_signals``; none for a Work Item or an utterance ``own_signals`` link to.
    """
    reports: dict[str, list[SuspectedInjection]] = {}
    proposals: dict[str, SignalProposal] = {}
    for injection in injections:
        source = injection.source
        if not isinstance(source, UtteranceCitation):
            continue
        if source.utterance_id not in proposals:
            proposal = _proposal(source, week)
            if any(signals_link(proposal, own) for own in own_signals):
                continue
            proposals[source.utterance_id] = proposal
        reports.setdefault(source.utterance_id, []).append(injection)
    ordinal = first_free_ordinal(own_signals, week)
    return tuple(
        ReportedInjectionSignal(
            signal=assign_signal_id(proposal, ordinal=ordinal + index),
            reports=tuple(reports[utterance_id]),
        )
        for index, (utterance_id, proposal) in enumerate(proposals.items())
    )
