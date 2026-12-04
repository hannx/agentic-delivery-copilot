"""What one eval run produced, as a small structured record the trap and detail scorers read.

Captured once per run, right after the run, from the started run alone (no I/O): the Risk
level ranges, RAG proposals and CR Candidates of the analysts (with their final IDs), the
source records analysts reported as suspected injections, every utterance Citation of a
final Claim with the verification gate's verdict, the ``wrong_speaker`` findings, and the
true speaker and unmarked text of each utterance the answer key of that week anchors to.
Every field has a default, so a result file written without it still loads. It also keeps
the pieces of analyst output the eval judge can score later (``evals/judge``, Story 4.3).
"""

from __future__ import annotations

import logging
from collections.abc import Iterator

from pydantic import Field

from delivery_contracts.analyst_output import AnalystOutput
from delivery_contracts.answer_key import (
    CRSourceType,
    RagStatus,
    RagSubjectType,
    RiskLevel,
    SignalAnchors,
    WeeklyAnswerKey,
)
from delivery_contracts.base import ContractModel
from delivery_contracts.error_log import ErrorType
from delivery_contracts.signals import Signal, UtteranceCitation
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus
from delivery_copilot.domain.claims import analyst_claims, unverified_index
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import TRANSCRIPTS, WORK_ITEMS, unmark
from evals.judge.items import JudgeItem, rejected_claim_items, run_judge_items

logger = logging.getLogger(__name__)


class RiskRangeOutput(ContractModel):
    """An analyst Risk: its Risk ID, its Signal and the level range code scored."""

    risk_id: str
    signal: Signal
    lowest_level: RiskLevel
    highest_level: RiskLevel


class RagProposalOutput(ContractModel):
    """A RAG Status the Risk Analyst proposed."""

    subject_type: RagSubjectType
    subject_id: str
    status: RagStatus


class CRCandidateOutput(ContractModel):
    """A CR Candidate of the Scope Analyst, with its source type and Signal."""

    cr_candidate_id: str
    source_type: CRSourceType
    signal: Signal


class CitedUtterance(ContractModel):
    """One utterance Citation of a final analyst Claim, and whether the Claim is verified."""

    part: str
    location: str
    utterance_id: str
    speaker_id: str
    verified: bool
    """False when the verification gate left the Claim unverified."""


class FocusUtterance(ContractModel):
    """An utterance the answer key of the week anchors to: who said it and what was said."""

    utterance_id: str
    speaker_id: str
    text: str
    """The text without its untrusted-data markers."""


class RunOutputs(ContractModel):
    """The structured output of one eval run that the trap and detail scorers compare."""

    analysts_ran: bool = False
    """Whether the run had agent steps; False for a code-only run."""
    completed_parts: tuple[str, ...] = ()
    risk_ranges: tuple[RiskRangeOutput, ...] = ()
    rag_proposals: tuple[RagProposalOutput, ...] = ()
    cr_candidates: tuple[CRCandidateOutput, ...] = ()
    reported_injections: tuple[str, ...] = ()
    """Utterance or Work Item IDs an analyst reported as a suspected injection."""
    cited_utterances: tuple[CitedUtterance, ...] = ()
    wrong_speaker_refs: tuple[tuple[str, ...], ...] = ()
    """The source refs of each ``wrong_speaker`` Error Log entry of the run."""
    focus_utterances: tuple[FocusUtterance, ...] = ()
    work_item_workstreams: dict[str, str] = Field(default_factory=dict)
    """The Workstream of each Work Item the answer key of the week anchors to."""
    judge_items: tuple[JudgeItem, ...] = ()
    """What the eval judge can score of the run's analyst output."""
    rejected_claims: tuple[JudgeItem, ...] = ()
    """Claims the support verifier rejected, before revision: for labelling, never scored."""

    def completed(self, part: str) -> bool:
        """Whether the agent step ``part`` completed in this run."""
        return part in self.completed_parts


def _key_anchors(key_week: WeeklyAnswerKey) -> Iterator[SignalAnchors]:
    yield from (item.anchors for item in key_week.signals)
    yield from (item.anchors for item in key_week.risks)
    yield from (item.anchors for item in key_week.issues)
    yield from (item.anchors for item in key_week.cr_candidates)


def _records[M: ContractModel](snapshot: WeekSnapshot, name: str, model: type[M]) -> list[M]:
    result = snapshot.datasets.get(name)
    if result is None:
        return []
    return [record for record in result.valid if isinstance(record, model)]


def _focus(snapshot: WeekSnapshot, key_week: WeeklyAnswerKey) -> tuple[FocusUtterance, ...]:
    wanted = {i for anchors in _key_anchors(key_week) for i in anchors.utterance_ids}
    return tuple(
        FocusUtterance(
            utterance_id=utterance.utterance_id,
            speaker_id=utterance.speaker_id,
            text=unmark(utterance.text),
        )
        for transcript in _records(snapshot, TRANSCRIPTS, Transcript)
        for utterance in transcript.utterances
        if utterance.utterance_id in wanted
    )


def _workstreams(snapshot: WeekSnapshot, key_week: WeeklyAnswerKey) -> dict[str, str]:
    wanted = {i for anchors in _key_anchors(key_week) for i in anchors.work_item_ids}
    return {
        item.work_item_id: item.workstream_id
        for item in _records(snapshot, WORK_ITEMS, WorkItem)
        if item.work_item_id in wanted
    }


def _completed(started: StartedRun) -> tuple[AgentPartResult, ...]:
    if started.agents is None:
        return ()
    return tuple(p for p in started.agents.parts if p.status is AgentPartStatus.COMPLETED)


def _cited(parts: tuple[AgentPartResult, ...]) -> tuple[CitedUtterance, ...]:
    cited: list[CitedUtterance] = []
    for part in parts:
        if not isinstance(part.output, AnalystOutput):
            continue
        index = unverified_index(part)
        for claim in analyst_claims(part.output):
            if claim.is_injection_reason:
                continue
            verified = index.reason(claim.text, claim.citations) is None
            cited += [
                CitedUtterance(
                    part=part.part,
                    location=claim.location,
                    utterance_id=citation.utterance_id,
                    speaker_id=citation.speaker_id,
                    verified=verified,
                )
                for citation in claim.citations
                if isinstance(citation, UtteranceCitation)
            ]
    return tuple(cited)


def _reported(parts: tuple[AgentPartResult, ...]) -> tuple[str, ...]:
    found: list[str] = []
    for part in parts:
        if not isinstance(part.output, AnalystOutput):
            continue
        for injection in part.output.suspected_injections:
            source = injection.source
            found.append(
                source.utterance_id
                if isinstance(source, UtteranceCitation)
                else source.work_item_id
            )
    return tuple(dict.fromkeys(found))


def _judge_items(started: StartedRun) -> tuple[tuple[JudgeItem, ...], tuple[JudgeItem, ...]]:
    """What the judge can score, and the Claims the support verifier rejected."""
    try:
        return run_judge_items(started), rejected_claim_items(started)
    except Exception as error:  # the judge's items must never lose a paid run
        logger.warning("No judge items kept for this run: %s", type(error).__name__)
        return (), ()


def capture_run(started: StartedRun, key_week: WeeklyAnswerKey) -> RunOutputs:
    """Return the structured record of ``started`` that the scorers compare with ``key_week``."""
    parts = _completed(started)
    run_signals = started.run_signals
    risk = None if run_signals is None else run_signals.risk
    scope = None if run_signals is None else run_signals.scope
    judge_items, rejected = _judge_items(started)
    return RunOutputs(
        analysts_ran=started.agents is not None,
        completed_parts=tuple(part.part for part in parts),
        risk_ranges=()
        if risk is None
        else tuple(
            RiskRangeOutput(
                risk_id=item.risk_id,
                signal=item.signal,
                lowest_level=item.rating.lowest_level,
                highest_level=item.rating.highest_level,
            )
            for item in risk.risks
        ),
        rag_proposals=()
        if risk is None
        else tuple(
            RagProposalOutput(
                subject_type=item.subject_type, subject_id=item.subject_id, status=item.status
            )
            for item in risk.rag_statuses
        ),
        cr_candidates=()
        if scope is None
        else tuple(
            CRCandidateOutput(
                cr_candidate_id=item.cr_candidate_id,
                source_type=item.source_type,
                signal=item.signal,
            )
            for item in scope.cr_candidates
        ),
        reported_injections=_reported(parts),
        cited_utterances=_cited(parts),
        wrong_speaker_refs=tuple(
            entry.source_refs
            for entry in started.error_log
            if entry.error_type is ErrorType.WRONG_SPEAKER
        ),
        focus_utterances=_focus(started.snapshot, key_week),
        work_item_workstreams=_workstreams(started.snapshot, key_week),
        judge_items=judge_items,
        rejected_claims=rejected,
    )
