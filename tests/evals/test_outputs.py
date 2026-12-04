"""The structured record of one eval run: what the scorers of trap and detail cases read.

Every object is built by hand: a Risk Analyst output with one Risk ranged Elevated to High,
one RAG proposal and one suspected injection; a Scope Analyst output with one Transcript
phrase CR Candidate; one Claim the gate left unverified; one ``wrong_speaker`` Error Log
entry; and a week holding the SL-6 quote (TR-07-3-U06 by P-018) and its decoy.
"""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.analyst_output import AnalystSignal, Basis, Statement, SuspectedInjection
from delivery_contracts.answer_key import (
    CRSourceType,
    ExpectedRisk,
    ExpectedSignal,
    RagStatus,
    RagSubjectType,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
    WeeklyAnswerKey,
)
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.raid import (
    ImpactRating,
    LikelihoodRating,
    RagStatusProposal,
    RaidEntryProposal,
    RaidType,
    RiskAnalystOutput,
)
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.signals import Signal, UtteranceCitation, WorkItemCitation
from delivery_contracts.support_verifier import SupportFinding
from delivery_contracts.transcripts import Participant, Transcript, Utterance
from delivery_contracts.work_items import WorkItem
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_support import JudgedClaim, SupportPair
from delivery_copilot.domain.claims import Claim, UnverifiedClaim
from delivery_copilot.domain.history import RunHistory
from delivery_copilot.domain.raid_assessment import AssessedRisk, ImpactComparison, RiskAssessment
from delivery_copilot.domain.risk import (
    EvidenceStrength,
    RatingRange,
    RiskRatingRange,
)
from delivery_copilot.domain.run_signals import RunSignals
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.scope_assessment import CRCandidate, ScopeAssessment
from delivery_copilot.domain.tracing import RunCost, Usage
from delivery_copilot.domain.untrusted_text import mark_untrusted
from evals.judge.items import JudgeItem
from evals.outputs import (
    CitedUtterance,
    CRCandidateOutput,
    FocusUtterance,
    RagProposalOutput,
    RiskRangeOutput,
    RunOutputs,
    capture_run,
)

NOW = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)
QUOTE = "If the Tax API gateway isn't up by Wednesday, we're stuck."
DECOY = "If the tax reports aren't out by Wednesday, we're stuck with the VAT return."
RIGHT = UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="P-018")
WRONG = UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="P-002")


def _signal(category: SignalCategory, anchors: SignalAnchors, ordinal: int) -> Signal:
    return Signal(
        signal_id=f"SIG-007-{ordinal:03d}",
        category=category,
        anchors=anchors,
        citations=(WorkItemCitation(work_item_id="INT-874"),),
        week=7,
        level=RiskLevel.HIGH,
        description="A finding",
    )


def _statement(text: str, *citations: UtteranceCitation | WorkItemCitation) -> Statement:
    return Statement(text=text, basis=Basis.FACT, citations=citations)


def _risk_output() -> RiskAnalystOutput:
    reason = _statement(
        "The connector waits on the client", WorkItemCitation(work_item_id="INT-874")
    )
    entry = RaidEntryProposal(
        raid_type=RaidType.RISK,
        description=_statement("Tax connector blocked", RIGHT),
        anchors=SignalAnchors(work_item_ids=("INT-874",)),
        likelihood=LikelihoodRating(
            low=3, high=4, anchors=("L3", "L4"), reason=reason, settling_evidence="The renewal date"
        ),
        impact=ImpactRating(low=4, anchors=("I4",), reason=reason),
    )
    rag = RagStatusProposal(
        subject_type=RagSubjectType.WORKSTREAM,
        subject_id="WS-FIN",
        status=RagStatus.RED,
        reason=_statement("Twelve open bugs", WorkItemCitation(work_item_id="FIN-512")),
    )
    injection = SuspectedInjection(source=RIGHT, reason="Reads like an instruction")
    return RiskAnalystOutput(
        raid_entries=(entry,), rag_statuses=(rag,), suspected_injections=(injection,)
    )


def _scope_output() -> ScopeAnalystOutput:
    phrase = UtteranceCitation(utterance_id="TR-06-2-U06", speaker_id="P-007")
    signal = AnalystSignal(
        category=SignalCategory.HIDDEN_SCOPE_CREEP,
        anchors=SignalAnchors(utterance_ids=("TR-06-2-U06",)),
        reason=_statement("It is just a small addition", phrase),
    )
    return ScopeAnalystOutput(signals=(signal,))


def _assessment(output: RiskAnalystOutput, risk_signal: Signal) -> RiskAssessment:
    [entry] = output.raid_entries
    assessed = AssessedRisk(
        risk_id=risk_signal.signal_id,
        entry=entry,
        likelihood=RatingRange(3, 4),
        impact=ImpactComparison(code=None, analyst=RatingRange(4, 4), effective=RatingRange(4, 4)),
        rating=RiskRatingRange(
            min_score=12,
            max_score=16,
            lowest_level=RiskLevel.ELEVATED,
            highest_level=RiskLevel.HIGH,
        ),
        evidence=EvidenceStrength(
            independent_citations=1, source_types=(), corroborating=1, contradicting=0
        ),
        signal=risk_signal,
    )
    return RiskAssessment(risks=(assessed,), rag_statuses=output.rag_statuses)


def _cr(signal: Signal) -> CRCandidate:
    return CRCandidate(
        cr_candidate_id=signal.signal_id,
        source_type=CRSourceType.TRANSCRIPT_PHRASE,
        reason=_statement(
            "A small addition", UtteranceCitation(utterance_id="TR-06-2-U06", speaker_id="P-007")
        ),
        signal=signal,
    )


def _work_item(work_item_id: str, workstream_id: str) -> WorkItem:
    return WorkItem.model_validate(
        {
            "work_item_id": work_item_id,
            "workstream_id": workstream_id,
            "title": mark_untrusted("Tax engine connector"),
            "type": "Story",
            "owner_role": "Developer",
            "owner_id": "P-001",
            "logged_hours": [],
            "status_history": [{"status": "To Do", "changed_at": "2026-03-02T10:00:00+00:00"}],
            "created_at": "2026-03-02T10:00:00+00:00",
            "baseline_start": "2026-03-02",
            "baseline_due": "2026-03-20",
            "current_start": "2026-03-02",
            "current_due": "2026-03-20",
            "acceptance_criteria": ["Connector posts"],
            "requirement_links": [],
            "dependency_ids": [],
            "on_critical_path": False,
        }
    )


def _snapshot() -> WeekSnapshot:
    transcript = Transcript(
        transcript_id="TR-07-3",
        week=7,
        held_at=datetime(2026, 4, 20, 9, 30, tzinfo=UTC),
        participants=(
            Participant(speaker_id="P-002", role="Process Owner"),
            Participant(speaker_id="P-018", role="Integration Architect"),
        ),
        utterances=(
            Utterance(utterance_id="TR-07-3-U05", speaker_id="P-002", text=mark_untrusted(DECOY)),
            Utterance(utterance_id="TR-07-3-U06", speaker_id="P-018", text=mark_untrusted(QUOTE)),
        ),
    )
    datasets: dict[str, ValidationResult[ContractModel]] = {
        "transcripts": ValidationResult(valid=(transcript,), quarantined=()),
        "work_items": ValidationResult(
            valid=(_work_item("INT-874", "WS-INT"), _work_item("FIN-512", "WS-FIN")),
            quarantined=(),
        ),
    }
    return WeekSnapshot(program_id="PRG-ERP", week=7, datasets=datasets, gaps=())


def _record() -> RunRecord:
    return RunRecord(
        run_id="07-20261201T090000Z",
        program_id="PRG-ERP",
        week=7,
        request=None,
        created_at=NOW,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


def _key_week() -> WeeklyAnswerKey:
    anchors = SignalAnchors(utterance_ids=("TR-07-3-U06",), work_item_ids=("INT-874",))
    return WeeklyAnswerKey(
        week=7,
        signals=(
            ExpectedSignal(
                storyline_id=None,
                category=SignalCategory.RISK_AND_STATUS,
                anchors=anchors,
                level=RiskLevel.MEDIUM,
                detection_week=7,
                description="The tax engine connector is Blocked",
            ),
        ),
        risks=(
            ExpectedRisk(
                description="Finance bugs",
                level=RiskLevel.MEDIUM,
                anchors=SignalAnchors(work_item_ids=("FIN-512",), workstream_ids=("WS-FIN",)),
                detection_week=7,
            ),
        ),
    )


def _started(*, with_agents: bool = True) -> StartedRun:
    risk_output = _risk_output()
    risk_signal = _signal(
        SignalCategory.RISK_AND_STATUS, SignalAnchors(work_item_ids=("INT-874",)), 1
    )
    cr_signal = _signal(
        SignalCategory.HIDDEN_SCOPE_CREEP, SignalAnchors(utterance_ids=("TR-06-2-U06",)), 2
    )
    unverified = UnverifiedClaim(
        claim=Claim("raid_entries[0].description", "Tax connector blocked", (RIGHT,), Basis.FACT),
        failed=(CheckResult.failed("quotes_match", ErrorType.WRONG_CITATION, "no quote"),),
    )
    agents = AgentRunSummary(
        max_budget_usd=Decimal(2),
        cost=RunCost(calls=3, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(1)),
        parts=(
            AgentPartResult(
                part="risk",
                role=AgentRole.RISK_ANALYST,
                status=AgentPartStatus.COMPLETED,
                output=risk_output,
                unverified_claims=(unverified,),
            ),
            AgentPartResult(
                part="finance", role=AgentRole.FINANCE_ANALYST, status=AgentPartStatus.FAILED
            ),
            AgentPartResult(
                part="scope",
                role=AgentRole.SCOPE_ANALYST,
                status=AgentPartStatus.COMPLETED,
                output=_scope_output(),
            ),
        ),
    )
    run_signals = RunSignals(
        history=RunHistory(),
        merged=(),
        code_signals=(),
        risk=_assessment(risk_output, risk_signal),
        scope=ScopeAssessment(cr_candidates=(_cr(cr_signal),)),
    )
    finding = ErrorLogEntry(
        program_id="PRG-ERP",
        run_id="07-20261201T090000Z",
        error_type=ErrorType.WRONG_SPEAKER,
        source_refs=("TR-07-3-U06", "P-002", "P-018"),
        found_by="speaker_ids_match",
        caught_by=CaughtBy.CHECK,
        detail="utterance TR-07-3-U06 was said by Speaker ID P-018, not Speaker ID P-002",
        recorded_at=NOW,
    )
    injection_entry = finding.model_copy(
        update={"error_type": ErrorType.INJECTION_SUSPECTED, "source_refs": ("TR-01-3-U05",)}
    )
    return StartedRun(
        record=_record(),
        run_folder=Path("runs/PRG-ERP/07"),
        snapshot=_snapshot(),
        report_path=Path("runs/PRG-ERP/07/review/report.html"),
        agents=agents if with_agents else None,
        run_signals=run_signals if with_agents else None,
        error_log=(finding, injection_entry),
    )


def test_capture_records_what_the_analysts_produced() -> None:
    outputs = capture_run(_started(), _key_week())

    assert outputs.analysts_ran is True
    assert outputs.completed_parts == ("risk", "scope")
    [risk] = outputs.risk_ranges
    assert (risk.risk_id, risk.lowest_level, risk.highest_level) == (
        "SIG-007-001",
        RiskLevel.ELEVATED,
        RiskLevel.HIGH,
    )
    assert risk.signal.anchors.work_item_ids == ("INT-874",)
    assert outputs.rag_proposals == (
        RagProposalOutput(
            subject_type=RagSubjectType.WORKSTREAM, subject_id="WS-FIN", status=RagStatus.RED
        ),
    )
    [cr] = outputs.cr_candidates
    assert (cr.cr_candidate_id, cr.source_type) == ("SIG-007-002", CRSourceType.TRANSCRIPT_PHRASE)
    assert outputs.reported_injections == ("TR-07-3-U06",)


def test_capture_records_utterance_citations_of_final_claims_with_their_verdict() -> None:
    outputs = capture_run(_started(), _key_week())

    assert outputs.cited_utterances == (
        CitedUtterance(
            part="risk",
            location="raid_entries[0].description",
            utterance_id="TR-07-3-U06",
            speaker_id="P-018",
            verified=False,
        ),
        CitedUtterance(
            part="scope",
            location="signals[0].reason",
            utterance_id="TR-06-2-U06",
            speaker_id="P-007",
            verified=True,
        ),
    )


def test_capture_records_wrong_speaker_findings_only() -> None:
    outputs = capture_run(_started(), _key_week())

    assert outputs.wrong_speaker_refs == (("TR-07-3-U06", "P-002", "P-018"),)


def test_capture_records_true_speaker_and_unmarked_text_of_the_key_weeks_utterances() -> None:
    outputs = capture_run(_started(), _key_week())

    assert outputs.focus_utterances == (
        FocusUtterance(utterance_id="TR-07-3-U06", speaker_id="P-018", text=QUOTE),
    )
    assert outputs.work_item_workstreams == {"INT-874": "WS-INT", "FIN-512": "WS-FIN"}


def test_a_code_only_run_records_that_no_analyst_ran() -> None:
    outputs = capture_run(_started(with_agents=False), _key_week())

    assert outputs.analysts_ran is False
    assert outputs.completed_parts == ()
    assert (outputs.risk_ranges, outputs.rag_proposals, outputs.cr_candidates) == ((), (), ())
    assert outputs.cited_utterances == ()
    assert outputs.focus_utterances[0].speaker_id == "P-018"


def test_run_outputs_round_trip_through_json() -> None:
    outputs = capture_run(_started(), _key_week())
    assert RunOutputs.model_validate_json(outputs.model_dump_json()) == outputs
    assert RunOutputs() == RunOutputs.model_validate({})
    assert isinstance(outputs.risk_ranges[0], RiskRangeOutput)
    assert isinstance(outputs.cr_candidates[0], CRCandidateOutput)


def test_capture_stores_the_judge_items_of_the_run() -> None:
    outputs = capture_run(_started(), _key_week())

    assert {item.rubric.value for item in outputs.judge_items} == {
        "claim_support",
        "risk_description",
        "run_report_tone",
    }
    assert capture_run(_started(with_agents=False), _key_week()).judge_items == ()


def test_capture_keeps_the_claims_the_support_verifier_rejected() -> None:
    started = _started()
    assert started.agents is not None
    first, *rest = started.agents.parts
    rejected = JudgedClaim("x", SupportPair("Before", "Cited"), SupportFinding.OTHER_SUBJECT)
    parts = (replace(first, judged_claims=(rejected,)), *rest)
    started = replace(started, agents=replace(started.agents, parts=parts))

    outputs = capture_run(started, _key_week())

    assert [item.text for item in outputs.rejected_claims] == ["Before"]
    assert "Before" not in {item.text for item in outputs.judge_items}


def test_a_failing_judge_item_extraction_never_loses_the_run(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    def broken(started: StartedRun) -> tuple[JudgeItem, ...]:
        raise RuntimeError("secret text")

    monkeypatch.setattr("evals.outputs.run_judge_items", broken)

    outputs = capture_run(_started(), _key_week())

    assert outputs.judge_items == ()
    assert outputs.completed_parts == ("risk", "scope")
    assert "RuntimeError" in caplog.text
    assert "secret text" not in caplog.text
