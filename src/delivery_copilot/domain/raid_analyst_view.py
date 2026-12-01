"""What the RAID section shows of the Risk Analyst's work, scored by code (FR-12, FR-71).

Built from the ``risk`` part of the run's agent steps. When the step completed, its output
as scored by code and numbered in the run's merge (:func:`run_signals_of`) is shown as rows:
Risks with their Risk ID (the ID of the Signal it merged into, or its own), Risk Score (or
range, with "DM to decide"), anchors, impact from the data against the analyst's, evidence
strength, basis labels and Escalation; Issues; the analyst's Signals; and source text it
suspects of being an injection. A statement the verification gate left unverified carries
its reason (Story 3.9). When the step did not complete, one note names its status and the
code Signals stand alone.

RAG Statuses are gated by code (:func:`gate_rag_statuses`): a proposal whose data is missing
or not computed is shown as "Cannot assess" naming the gap; without a completed Risk
Analyst, every configured Workstream and loaded Milestone is.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from delivery_contracts.analyst_output import Statement
from delivery_contracts.answer_key import SignalAnchors
from delivery_contracts.base import ContractModel
from delivery_contracts.context import Milestone
from delivery_contracts.raid import RaidEntryProposal, RiskAnalystOutput
from delivery_contracts.signals import UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus
from delivery_copilot.domain.claims import ClaimIndex, unverified_index
from delivery_copilot.domain.compute_raid import measured_text
from delivery_copilot.domain.rag_gate import GatedRag, gate_rag_statuses
from delivery_copilot.domain.raid_assessment import (
    RANGE_DASH,
    RISK_PART,
    AssessedRisk,
    ImpactComparison,
    level_text,
    score_text,
)
from delivery_copilot.domain.raid_rubric import anchor_label
from delivery_copilot.domain.risk import EvidenceStrength, RatingRange
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.run_signals import run_signals_of

ANALYST_NOTE_PREFIX: Final = "Risk Analyst: "
ANALYST_NOTE_SUFFIX: Final = ". Only the Signals found by code are shown."
NO_RISK_TEXT: Final = "The Risk Analyst proposed no Risk this week."
NO_OUTPUT_STATUS: Final = "output missing or not a Risk Analyst output"
"""The status named when a completed step left no Risk Analyst output."""


@dataclass(frozen=True)
class StatementView:
    """A statement, its basis label (None for text that is not a Statement) and verdict.

    ``unverified`` is why the verification gate left it unverified; None when it passed.
    """

    text: str
    basis: str | None
    unverified: str | None = None


@dataclass(frozen=True)
class RatingView:
    """A likelihood or impact as the analyst gave it, with its anchors and reason."""

    value: str
    anchors: tuple[str, ...]
    reason: StatementView
    settling_evidence: str | None


@dataclass(frozen=True)
class AnalystRiskRow:
    """One Risk the analyst proposed, scored by code.

    Attributes:
        risk_id: The Risk ID (its Signal ID).
        description: What the Risk is, with its basis label.
        anchors: (record type, record ID) pairs it is anchored to.
        likelihood: The analyst's likelihood.
        impact: The analyst's impact.
        impact_used: The impact the score uses.
        impact_note: How the impact from the data and the analyst's compare; None without
            an impact from the data.
        score: Risk Score or range.
        level: Level or level range.
        dm_to_decide: Whether the levels differ, so the DM decides.
        any_five: Whether the any-5 rule lifted the top level.
        evidence: Evidence strength of its Citations.
        escalation: Whether it is a proposed Escalation.
    """

    risk_id: str
    description: StatementView
    anchors: tuple[tuple[str, str], ...]
    likelihood: RatingView
    impact: RatingView
    impact_used: str
    impact_note: str | None
    score: str
    level: str
    dm_to_decide: bool
    any_five: bool
    evidence: EvidenceStrength
    escalation: bool


@dataclass(frozen=True)
class AnalystItemRow:
    """An Issue, an analyst Signal or a RAG proposal: a label, a statement and anchors."""

    label: str
    statement: StatementView
    anchors: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class AnalystView:
    """Everything the section shows of the Risk Analyst's completed work."""

    risks: tuple[AnalystRiskRow, ...]
    escalations: tuple[str, ...]
    issues: tuple[AnalystItemRow, ...]
    signals: tuple[AnalystItemRow, ...]
    suspected_injections: tuple[AnalystItemRow, ...]
    no_risk_text: str = NO_RISK_TEXT


def anchor_pairs(anchors: SignalAnchors) -> tuple[tuple[str, str], ...]:
    """Return the records of ``anchors`` as (record type, record ID) pairs, in page order."""
    groups = (
        ("Dependency", anchors.dependency_ids),
        ("Work Item", anchors.work_item_ids),
        ("Milestone", anchors.milestone_ids),
        ("Workstream", anchors.workstream_ids),
        ("Assumption", anchors.assumption_ids),
        ("Utterance", anchors.utterance_ids),
        ("Drawdown", anchors.drawdown_ids),
    )
    return tuple((label, record_id) for label, ids in groups for record_id in ids)


def statement_view(statement: Statement, index: ClaimIndex) -> StatementView:
    """Return ``statement`` as shown, with its unverified reason from ``index``, if any."""
    return StatementView(
        text=statement.text, basis=statement.basis.value, unverified=index.statement(statement)
    )


def _range_text(rating: RatingRange) -> str:
    return (
        str(rating.low) if rating.low == rating.high else f"{rating.low}{RANGE_DASH}{rating.high}"
    )


def _rating(entry: RaidEntryProposal, which: str, index: ClaimIndex) -> RatingView:
    rating = entry.likelihood if which == "likelihood" else entry.impact
    if rating is None:  # pragma: no cover - a Risk always has both ratings (contract)
        msg = f"a Risk needs a {which}"
        raise ValueError(msg)
    return RatingView(
        value=_range_text(RatingRange(rating.low, rating.top)),
        anchors=tuple(anchor_label(anchor) for anchor in rating.anchors),
        reason=statement_view(rating.reason, index),
        settling_evidence=rating.settling_evidence,
    )


def _impact_note(impact: ImpactComparison) -> str | None:
    code = impact.code
    if code is None:
        return None
    computed = f"impact {code.impact} computed from the data ({measured_text(code)})"
    analyst = _range_text(impact.analyst)
    used = _range_text(impact.effective)
    if impact.raised:
        return f"Impact {used} is used: the analyst's impact {analyst} is above the {computed}."
    if impact.analyst.high == code.impact:
        if impact.analyst.low == impact.analyst.high:
            return f"The analyst's impact {analyst} matches the {computed}."
        return (
            f"The top of the analyst's impact {analyst} matches the {computed}; "
            f"impact {used} is used."
        )
    return f"The {computed} is used; the analyst's impact {analyst} is not."


def _risk_row(risk: AssessedRisk, index: ClaimIndex) -> AnalystRiskRow:
    return AnalystRiskRow(
        risk_id=risk.risk_id,
        description=statement_view(risk.entry.description, index),
        anchors=anchor_pairs(risk.entry.anchors),
        likelihood=_rating(risk.entry, "likelihood", index),
        impact=_rating(risk.entry, "impact", index),
        impact_used=_range_text(risk.impact.effective),
        impact_note=_impact_note(risk.impact),
        score=score_text(risk.rating),
        level=level_text(risk.rating),
        dm_to_decide=risk.rating.dm_to_decide,
        any_five=risk.any_five,
        evidence=risk.evidence,
        escalation=risk.escalation,
    )


def _item(
    label: str, statement: Statement, anchors: SignalAnchors | None, index: ClaimIndex
) -> AnalystItemRow:
    pairs = () if anchors is None else anchor_pairs(anchors)
    return AnalystItemRow(label=label, statement=statement_view(statement, index), anchors=pairs)


def _source_label(source: UtteranceCitation | WorkItemCitation) -> str:
    if isinstance(source, UtteranceCitation):
        return f"Utterance {source.utterance_id} (Speaker ID {source.speaker_id})"
    return f"Work Item {source.work_item_id}"


def _records[M: ContractModel](inputs: ReportInputs, name: str, model: type[M]) -> list[M]:
    result = inputs.snapshot.datasets.get(name)
    if result is None:
        return []
    return [record for record in result.valid if isinstance(record, model)]


def _view(output: RiskAnalystOutput, inputs: ReportInputs, index: ClaimIndex) -> AnalystView:
    assessment = run_signals_of(inputs).risk
    if assessment is None:  # pragma: no cover - the run's merge scored this completed output
        msg = "the run's Signals hold no Risk Analyst assessment"
        raise ValueError(msg)
    return AnalystView(
        risks=tuple(_risk_row(risk, index) for risk in assessment.risks),
        escalations=tuple(risk.risk_id for risk in assessment.escalations),
        issues=tuple(_item("Issue", e.description, e.anchors, index) for e in assessment.issues),
        signals=tuple(
            _item(f"{s.signal_id} ({s.level.value})", proposed.reason, s.anchors, index)
            for s, proposed in zip(assessment.signals, output.signals, strict=True)
        ),
        suspected_injections=tuple(
            AnalystItemRow(
                label=_source_label(injection.source),
                statement=StatementView(
                    text=injection.reason, basis=None, unverified=index.injection(injection)
                ),
                anchors=(),
            )
            for injection in assessment.suspected_injections
        ),
    )


def _risk_part(parts: Sequence[AgentPartResult]) -> AgentPartResult | None:
    return next((part for part in parts if part.part == RISK_PART), None)


def _rag_row(rag: GatedRag, index: ClaimIndex) -> AnalystItemRow:
    label = f"{rag.subject_type.value} {rag.subject_id}: {rag.status}"
    if rag.gap is None and rag.proposal is not None:
        return _item(label, rag.proposal.reason, None, index)
    gap = rag.gap or ""
    return AnalystItemRow(
        label=label,
        statement=StatementView(text=f"{gap[:1].upper()}{gap[1:]}.", basis=None),
        anchors=(),
    )


def gated_rag_statuses(inputs: ReportInputs) -> tuple[GatedRag, ...]:
    """The RAG Statuses of the run, gated by code on their data; empty for a code-only run."""
    part = None if inputs.agents is None else _risk_part(inputs.agents.parts)
    if part is None:
        return ()
    completed = part.status is AgentPartStatus.COMPLETED
    output = part.output if completed else None
    proposals = output.rag_statuses if isinstance(output, RiskAnalystOutput) else None
    status = None
    if proposals is None:
        status = NO_OUTPUT_STATUS if completed else part.status_text
    return gate_rag_statuses(
        proposals,
        missing_datasets={name for gap in inputs.snapshot.gaps for name in gap.datasets},
        not_computed={failure.key for failure in inputs.computed.failures},
        workstream_ids=tuple(ws.workstream_id for ws in inputs.config.workstreams),
        milestone_ids=tuple(m.milestone_id for m in _records(inputs, "milestones", Milestone)),
        analyst_missing=status,
    )


def rag_status_rows(inputs: ReportInputs) -> tuple[AnalystItemRow, ...]:
    """The RAG Statuses to show, gated by code on their data; empty for a code-only run."""
    part = None if inputs.agents is None else _risk_part(inputs.agents.parts)
    if part is None:
        return ()
    index = unverified_index(part)
    return tuple(_rag_row(rag, index) for rag in gated_rag_statuses(inputs))


def analyst_view(inputs: ReportInputs) -> tuple[AnalystView | None, str | None]:
    """Return the Risk Analyst's scored work, or the note naming why it is missing.

    Both are None when the run had no Risk Analyst step (a code-only run).
    """
    part = None if inputs.agents is None else _risk_part(inputs.agents.parts)
    if part is None:
        return None, None
    if part.status is not AgentPartStatus.COMPLETED:
        return None, f"{ANALYST_NOTE_PREFIX}{part.status_text}{ANALYST_NOTE_SUFFIX}"
    if not isinstance(part.output, RiskAnalystOutput):
        return None, f"{ANALYST_NOTE_PREFIX}{NO_OUTPUT_STATUS}{ANALYST_NOTE_SUFFIX}"
    return _view(part.output, inputs, unverified_index(part)), None
