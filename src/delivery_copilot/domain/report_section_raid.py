"""Run Report section: RAID, the Risk and status Signals of code and the Risk Analyst (FR-12).

Shows each category 5 Signal raised by the ``raid`` compute step (a blocked Dependency on the
critical path) with its Signal ID, level, description, anchors and the evidence strength
computed by code from its Citations. When the step was skipped or failed, the section says
why; otherwise, without a Signal, it says there is no blocked critical-path Dependency.

Beside them it shows the Risk Analyst's work, scored by code (``raid_analyst_view``): each
Risk's Risk ID, Risk Score or range ("DM to decide"), anchors, evidence strength, basis
labels and Escalation. When the analyst's step did not complete, one note names its status.
RAG Statuses are gated by code: one whose data is missing reads "Cannot assess" (Story 3.8).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.answer_key import SignalCategory
from delivery_contracts.signals import Signal
from delivery_copilot.domain.compute import ComputeFailure
from delivery_copilot.domain.compute_raid import DATASETS, KEY, ORDER
from delivery_copilot.domain.raid_analyst_view import analyst_view, anchor_pairs, rag_status_rows
from delivery_copilot.domain.risk import EvidenceItem, EvidenceStrength, evidence_strength
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec
from delivery_copilot.domain.run_signals import run_signals_of

NO_SIGNAL_TEXT: Final = "No blocked critical-path Dependency this week."
NOT_COMPUTED_PREFIX: Final = "Not computed: "
SIGNALS_NOT_RUN_PREFIX: Final = "Signal check not run: "
RAG_TITLE: Final = "RAG Status proposals"


@dataclass(frozen=True)
class RaidSignalRow:
    """One code-detected RAID Signal as the page shows it.

    Attributes:
        signal_id: The code-assigned Signal ID.
        level: The level computed from the risk matrix.
        description: The Signal's description, with its Risk Score and impact anchor.
        anchors: (record type, record ID) pairs the Signal is anchored to.
        evidence: Evidence strength computed from its Citations.
    """

    signal_id: str
    level: str
    description: str
    anchors: tuple[tuple[str, str], ...]
    evidence: EvidenceStrength


def _row(signal: Signal) -> RaidSignalRow:
    return RaidSignalRow(
        signal_id=signal.signal_id,
        level=signal.level.value,
        description=signal.description,
        anchors=anchor_pairs(signal.anchors),
        evidence=evidence_strength(EvidenceItem(citation) for citation in signal.citations),
    )


def _note(failure: ComputeFailure | None) -> str | None:
    if failure is None:
        return None
    prefix = SIGNALS_NOT_RUN_PREFIX if failure.status == "signals_failed" else NOT_COMPUTED_PREFIX
    return f"{prefix}{failure.reason}"


def _build(inputs: ReportInputs) -> SectionData:
    computed = inputs.computed
    note = _note(computed.failure_of(KEY))
    rows = tuple(
        _row(signal)
        for signal in run_signals_of(inputs).code_signals
        if signal.category is SignalCategory.RISK_AND_STATUS
    )
    analyst, analyst_note = analyst_view(inputs)
    return {
        "note": note,
        "signals": rows,
        "empty_text": NO_SIGNAL_TEXT,
        "analyst": analyst,
        "analyst_note": analyst_note,
        "rag_statuses": rag_status_rows(inputs),
        "rag_title": RAG_TITLE,
    }


SECTION: Final = SectionSpec(key=KEY, title="RAID", order=ORDER, datasets=DATASETS, build=_build)
"""The RAID section, discovered by its module name."""
