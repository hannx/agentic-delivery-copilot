"""Run Report section: Scope Creep and CR Candidates proposed by the Scope Analyst (FR-16).

Built from the ``scope`` part of the run's agent steps. When the step completed, its output
is turned into CR Candidates by code (:func:`assess_scope_analyst_output`) and shown as
proposals for the DM: each CR Candidate's ID (its category 4 Signal's ID), source type,
basis-labelled reason and Citations (an utterance with its Speaker ID, a Work Item), then the
reopened Work Items judged within scope, those it did not judge, the judgements code
ignored, the analyst's own Signals and the source text it suspects of being an injection.
A statement the verification gate left unverified carries its reason (Story 3.9).
When the step did not complete, one note names its status; the Reopened Work Items section
still lists the reopened Work Items. A code-only run shows nothing here.

CR Candidate IDs are the IDs of their Signals after the run's merge (:func:`run_signals_of`):
a CR Candidate that links a code Signal or last week's final Signal carries that ID.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from delivery_contracts.analyst_output import Statement
from delivery_contracts.scope import ReopenedJudgement, ScopeAnalystOutput
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus
from delivery_copilot.domain.claims import ClaimIndex, unverified_index
from delivery_copilot.domain.raid_analyst_view import StatementView, anchor_pairs, statement_view
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec
from delivery_copilot.domain.run_signals import run_signals_of
from delivery_copilot.domain.scope_analyst_inputs import INPUT_DATASETS
from delivery_copilot.domain.scope_assessment import SCOPE_PART, CRCandidate

KEY: Final = "scope"
ORDER: Final = 660
DM_DECIDES_TEXT: Final = (
    "These CR Candidates are proposals for the DM, who decides which become Change Requests."
)
NO_CANDIDATE_TEXT: Final = "The Scope Analyst proposed no CR Candidate this week."
NOTE_PREFIX: Final = "Scope Analyst: "
NOTE_SUFFIX: Final = ". No CR Candidate is proposed."
NO_OUTPUT_STATUS: Final = "output missing or not a Scope Analyst output"
"""The status named when a completed step left no Scope Analyst output."""


@dataclass(frozen=True)
class CRCandidateRow:
    """One CR Candidate as the page shows it.

    Attributes:
        cr_candidate_id: The CR Candidate ID (its Signal ID).
        source_type: How it was found.
        level: The level code set for its Signal.
        reason: The analyst's statement with its basis label.
        citations: Each Citation as shown, e.g. an utterance with its Speaker ID.
        anchors: (record type, record ID) pairs its Signal is anchored to.
    """

    cr_candidate_id: str
    source_type: str
    level: str
    reason: StatementView
    citations: tuple[str, ...]
    anchors: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class ScopeItemRow:
    """A judgement, an analyst Signal or a suspected injection: a label and a statement."""

    label: str
    statement: StatementView
    citations: tuple[str, ...] = ()


@dataclass(frozen=True)
class ScopeView:
    """Everything the section shows of the Scope Analyst's completed work."""

    cr_candidates: tuple[CRCandidateRow, ...]
    within_scope: tuple[ScopeItemRow, ...]
    ignored: tuple[ScopeItemRow, ...]
    unjudged: tuple[str, ...]
    signals: tuple[ScopeItemRow, ...]
    suspected_injections: tuple[ScopeItemRow, ...]
    dm_decides_text: str = DM_DECIDES_TEXT
    no_candidate_text: str = NO_CANDIDATE_TEXT


def citation_label(citation: Citation) -> str:
    """A Citation as the page shows it; an utterance carries its Speaker ID."""
    if isinstance(citation, UtteranceCitation):
        return f"Utterance {citation.utterance_id} (Speaker ID {citation.speaker_id})"
    if isinstance(citation, FactCitation):
        return f"Fact {citation.fact_id}"
    return f"Work Item {citation.work_item_id}"


def _citations(statement: Statement) -> tuple[str, ...]:
    return tuple(citation_label(citation) for citation in statement.citations)


def _candidate_row(candidate: CRCandidate, index: ClaimIndex) -> CRCandidateRow:
    return CRCandidateRow(
        cr_candidate_id=candidate.cr_candidate_id,
        source_type=candidate.source_type.value,
        level=candidate.signal.level.value,
        reason=statement_view(candidate.reason, index),
        citations=_citations(candidate.reason),
        anchors=anchor_pairs(candidate.signal.anchors),
    )


def _judgement_row(judgement: ReopenedJudgement, index: ClaimIndex) -> ScopeItemRow:
    return ScopeItemRow(
        label=judgement.work_item_id,
        statement=statement_view(judgement.reason, index),
        citations=_citations(judgement.reason),
    )


def _part(parts: Sequence[AgentPartResult], name: str) -> AgentPartResult | None:
    return next((part for part in parts if part.part == name), None)


def _view(output: ScopeAnalystOutput, inputs: ReportInputs, index: ClaimIndex) -> ScopeView:
    assessment = run_signals_of(inputs).scope
    if assessment is None:  # pragma: no cover - the run's merge assessed this completed output
        msg = "the run's Signals hold no Scope Analyst assessment"
        raise ValueError(msg)
    return ScopeView(
        cr_candidates=tuple(_candidate_row(c, index) for c in assessment.cr_candidates),
        within_scope=tuple(_judgement_row(j, index) for j in assessment.within_scope),
        ignored=tuple(_judgement_row(j, index) for j in assessment.ignored),
        unjudged=assessment.unjudged,
        signals=tuple(
            ScopeItemRow(
                label=f"{signal.signal_id} ({signal.level.value})",
                statement=statement_view(proposed.reason, index),
                citations=_citations(proposed.reason),
            )
            for signal, proposed in zip(assessment.signals, output.signals, strict=True)
        ),
        suspected_injections=tuple(
            ScopeItemRow(
                label=citation_label(injection.source),
                statement=StatementView(
                    text=injection.reason, basis=None, unverified=index.injection(injection)
                ),
            )
            for injection in assessment.suspected_injections
        ),
    )


def scope_view(inputs: ReportInputs) -> tuple[ScopeView | None, str | None]:
    """Return the Scope Analyst's work as CR Candidates, or the note naming why it is missing.

    Both are None when the run had no Scope Analyst step (a code-only run).
    """
    parts = () if inputs.agents is None else inputs.agents.parts
    part = _part(parts, SCOPE_PART)
    if part is None:
        return None, None
    if part.status is not AgentPartStatus.COMPLETED:
        return None, f"{NOTE_PREFIX}{part.status_text}{NOTE_SUFFIX}"
    if not isinstance(part.output, ScopeAnalystOutput):
        return None, f"{NOTE_PREFIX}{NO_OUTPUT_STATUS}{NOTE_SUFFIX}"
    return _view(part.output, inputs, unverified_index(part)), None


def _build(inputs: ReportInputs) -> SectionData:
    view, note = scope_view(inputs)
    return {"view": view, "note": note}


SECTION: Final = SectionSpec(
    key=KEY,
    title="Scope Creep and CR Candidates",
    order=ORDER,
    datasets=INPUT_DATASETS,
    build=_build,
)
"""The Scope Creep and CR Candidates section, discovered by its module name."""
