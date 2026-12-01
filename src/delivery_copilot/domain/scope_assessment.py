"""Turn the Scope Analyst's output into CR Candidates with IDs (FR-16, G-8).

Code keeps the list of reopened Work Items; the analyst only judges each one. An "outside"
judgement on a listed Work Item becomes a Reopened Work Item CR Candidate; a "within"
judgement is listed as judged within scope; a judgement on any other Work Item is ignored
and listed as ignored. The analyst's own Transcript phrase and Contradiction proposals follow.

Each CR Candidate becomes a category 4 Signal whose code-assigned Signal ID is its CR
Candidate ID, at the named level :data:`CR_CANDIDATE_LEVEL`, anchored to the Work Items and
utterances it cites. IDs start at ``first_ordinal`` (after this week's code Signals and the
Risk Analyst's, until Story 3.8 moves numbering into the merge): Reopened Work Item CR
Candidates first, then the analyst's proposals, then the analyst's own Signals.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from delivery_contracts.analyst_output import Statement, SuspectedInjection
from delivery_contracts.answer_key import CRSourceType, RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.scope import ReopenedJudgement, ScopeAnalystOutput, ScopeVerdict
from delivery_contracts.signals import (
    Citation,
    Signal,
    SignalProposal,
    UtteranceCitation,
    WorkItemCitation,
)
from delivery_copilot.domain.signals import assign_signal_id

SCOPE_PART: Final = "scope"
"""The part of the run the Scope Analyst does (its agent step); the scope section reads it."""
CR_CANDIDATE_LEVEL: Final = RiskLevel.MEDIUM
"""The level of every CR Candidate's Signal, as in the storyline scripts; set by code."""
SCOPE_SIGNAL_LEVEL: Final = RiskLevel.MEDIUM
"""The level of the Scope Analyst's own category 4 Signals (not CR Candidates); set by code."""


@dataclass(frozen=True)
class CRCandidate:
    """A CR Candidate with its code-assigned ID.

    Attributes:
        cr_candidate_id: The CR Candidate ID: the ``signal_id`` of its Signal.
        source_type: How it was found.
        reason: The analyst's basis-labelled statement, with its Citations.
        signal: Its category 4 Signal.
        work_item_id: The reopened Work Item, for a Reopened Work Item CR Candidate.
    """

    cr_candidate_id: str
    source_type: CRSourceType
    reason: Statement
    signal: Signal
    work_item_id: str | None = None


@dataclass(frozen=True)
class ScopeAssessment:
    """Everything code made of one Scope Analyst output."""

    cr_candidates: tuple[CRCandidate, ...] = ()
    within_scope: tuple[ReopenedJudgement, ...] = ()
    """Reopened Work Items the analyst judged within their scope: no CR Candidate."""
    ignored: tuple[ReopenedJudgement, ...] = ()
    """Judgements on Work Items that are not on code's reopened list."""
    unjudged: tuple[str, ...] = ()
    """Reopened Work Items on code's list the analyst did not judge, sorted by ID."""
    signals: tuple[Signal, ...] = ()
    """The analyst's own category 4 Signals, with code-assigned IDs."""
    suspected_injections: tuple[SuspectedInjection, ...] = ()

    @property
    def all_signals(self) -> tuple[Signal, ...]:
        """Every Signal of the output: the CR Candidates' first, then the analyst's own."""
        return (*(candidate.signal for candidate in self.cr_candidates), *self.signals)


def _anchors(citations: Iterable[Citation], first: str | None = None) -> SignalAnchors:
    """The Work Items and utterances cited, each once, ``first`` leading the Work Items."""
    cited = tuple(citations)
    work_items = [c.work_item_id for c in cited if isinstance(c, WorkItemCitation)]
    utterances = [c.utterance_id for c in cited if isinstance(c, UtteranceCitation)]
    leading = [] if first is None else [first]
    return SignalAnchors(
        work_item_ids=tuple(dict.fromkeys((*leading, *work_items))),
        utterance_ids=tuple(dict.fromkeys(utterances)),
    )


def _candidate(
    source_type: CRSourceType,
    reason: Statement,
    *,
    week: int,
    ordinal: int,
    work_item_id: str | None = None,
) -> CRCandidate:
    proposal = SignalProposal(
        category=SignalCategory.HIDDEN_SCOPE_CREEP,
        anchors=_anchors(reason.citations, work_item_id),
        citations=reason.citations,
        week=week,
        level=CR_CANDIDATE_LEVEL,
        description=f"CR Candidate ({source_type.value}): {reason.text}",
    )
    signal = assign_signal_id(proposal, ordinal=ordinal)
    return CRCandidate(
        cr_candidate_id=signal.signal_id,
        source_type=source_type,
        reason=reason,
        signal=signal,
        work_item_id=work_item_id,
    )


def assess_scope_analyst_output(
    output: ScopeAnalystOutput,
    *,
    week: int,
    reopened_ids: frozenset[str],
    first_ordinal: int,
) -> ScopeAssessment:
    """Turn the Scope Analyst's output into CR Candidates and give them their IDs.

    Args:
        output: The analyst's validated output.
        week: The run's week.
        reopened_ids: The reopened Work Items code found this week.
        first_ordinal: The first free Signal ordinal of the week.

    Raises:
        ValueError: If a Signal ID would need an ordinal above 999.
    """
    judgements = output.reopened_judgements
    outside = [
        j
        for j in judgements
        if j.work_item_id in reopened_ids and j.verdict is ScopeVerdict.OUTSIDE
    ]
    sources = [
        *((CRSourceType.REOPENED_WORK_ITEM, j.reason, j.work_item_id) for j in outside),
        *((p.source_type, p.description, None) for p in output.cr_candidates),
    ]
    candidates = tuple(
        _candidate(source, reason, week=week, ordinal=first_ordinal + index, work_item_id=item)
        for index, (source, reason, item) in enumerate(sources)
    )
    ordinal = first_ordinal + len(candidates)
    signals = tuple(
        assign_signal_id(
            SignalProposal(
                category=signal.category,
                anchors=signal.anchors,
                citations=signal.reason.citations,
                week=week,
                level=SCOPE_SIGNAL_LEVEL,
                description=signal.reason.text,
            ),
            ordinal=ordinal + index,
        )
        for index, signal in enumerate(output.signals)
    )
    return ScopeAssessment(
        cr_candidates=candidates,
        within_scope=tuple(
            j
            for j in judgements
            if j.work_item_id in reopened_ids and j.verdict is ScopeVerdict.WITHIN
        ),
        ignored=tuple(j for j in judgements if j.work_item_id not in reopened_ids),
        unjudged=tuple(sorted(reopened_ids - {j.work_item_id for j in judgements})),
        signals=signals,
        suspected_injections=output.suspected_injections,
    )
