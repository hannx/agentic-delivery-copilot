"""What the judge scores of a run: only what code cannot, with its evidence.

Every record is built by hand: one Work Item, one Transcript and one registered fact.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sample_steerco_pack import sample_pack

from delivery_contracts.analyst_output import (
    AnalystOutput,
    AnalystSignal,
    Basis,
    Statement,
    SuspectedInjection,
)
from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.raid import (
    ImpactRating,
    LikelihoodRating,
    RaidEntryProposal,
    RaidType,
    RiskAnalystOutput,
)
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation, WorkItemCitation
from delivery_contracts.support_verifier import SupportFinding
from delivery_contracts.transcripts import Participant, Transcript, Utterance
from delivery_contracts.work_items import WorkItem
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.claim_support import JudgedClaim, SupportPair
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.pack_draft import CUT_SLIDES
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage
from delivery_copilot.domain.untrusted_text import mark_untrusted
from evals.judge.items import JudgeItem, pack_judge_items, rejected_claim_items, run_judge_items
from evals.judge.rubrics import RubricId

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
ITEM = WorkItemCitation(work_item_id="INT-874")
SAID = UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="P-018")
FACT = FactCitation(fact_id="margin_vs_plan.program")


def _statement(text: str, *citations: Citation) -> Statement:
    basis = Basis.FACT if citations else Basis.HYPOTHESIS
    return Statement(text=text, basis=basis, citations=citations)


def _started(*parts: AgentPartResult) -> StartedRun:
    work_item = WorkItem.model_validate(
        {
            "work_item_id": "INT-874",
            "workstream_id": "WS-INT",
            "title": mark_untrusted("Tax engine connector"),
            "type": "Story",
            "owner_role": "Developer",
            "owner_id": "P-001",
            "logged_hours": [
                {"week": 6, "person_id": "P-001", "hours": "7.5"},
                {"week": 7, "person_id": "P-001", "hours": "4"},
            ],
            "status_history": [
                {"status": "To Do", "changed_at": "2026-03-02T10:00:00+00:00"},
                {"status": "Blocked", "changed_at": "2026-04-13T10:00:00+00:00"},
            ],
            "created_at": "2026-03-02T10:00:00+00:00",
            "baseline_start": "2026-03-02",
            "baseline_due": "2026-03-20",
            "current_start": "2026-03-02",
            "current_due": "2026-05-04",
            "acceptance_criteria": [mark_untrusted("Connector posts")],
            "requirement_links": [],
            "dependency_ids": ["DEP-01"],
            "on_critical_path": True,
            "description": mark_untrusted("Waits for the gateway"),
        }
    )
    transcript = Transcript(
        transcript_id="TR-07-3",
        week=7,
        held_at=NOW,
        participants=(Participant(speaker_id="P-018", role="Integration Architect"),),
        utterances=(
            Utterance(
                utterance_id="TR-07-3-U06",
                speaker_id="P-018",
                text=mark_untrusted("We are stuck without the gateway."),
            ),
        ),
    )
    datasets: dict[str, ValidationResult[ContractModel]] = {
        "transcripts": ValidationResult(valid=(transcript,), quarantined=()),
        "work_items": ValidationResult(valid=(work_item,), quarantined=()),
    }
    registry = FactRegistry()
    registry.add(
        Fact.model_validate(
            {
                "fact_id": "margin_vs_plan.program",
                "value": Decimal("0.0512"),
                "unit": FactUnit.PERCENT,
                "sources": (SourceReference(dataset="work_items"),),
            }
        )
    )
    return StartedRun(
        record=RunRecord(
            run_id="07-20261201T090000Z",
            program_id="PRG-ERP",
            week=7,
            request=None,
            created_at=NOW,
            datasets=(),
            gaps=(),
            source=SourceConfig(module="mcp_delivery_data.server"),
            config_sha256="0" * 64,
        ),
        run_folder=Path("run"),
        snapshot=WeekSnapshot(program_id="PRG-ERP", week=7, datasets=datasets, gaps=()),
        report_path=Path("report.html"),
        computed=ComputeResult(registry=registry, signals=(), failures=()),
        agents=AgentRunSummary(
            max_budget_usd=Decimal(2),
            cost=RunCost(calls=1, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(1)),
            parts=parts,
        ),
    )


def _part(output: AnalystOutput, status: AgentPartStatus = AgentPartStatus.COMPLETED) -> StartedRun:
    return _started(
        AgentPartResult(part="risk", role=AgentRole.RISK_ANALYST, status=status, output=output)
    )


def _signals(*reasons: Statement) -> AnalystOutput:
    return AnalystOutput(
        signals=tuple(
            AnalystSignal(
                category=SignalCategory.RISK_AND_STATUS,
                anchors=SignalAnchors(work_item_ids=("INT-874",)),
                reason=reason,
            )
            for reason in reasons
        )
    )


def _of(items: tuple[JudgeItem, ...], rubric: RubricId) -> list[JudgeItem]:
    return [item for item in items if item.rubric is rubric]


def test_a_non_numeric_claim_is_judged_with_the_text_it_cites() -> None:
    items = run_judge_items(_part(_signals(_statement("The connector is blocked", ITEM, SAID))))

    [item] = _of(items, RubricId.CLAIM_SUPPORT)
    assert (item.text, item.part, item.location) == (
        "The connector is blocked",
        "risk",
        "signals[0].reason",
    )
    for piece in (
        "INT-874",
        "Tax engine connector",
        "Blocked since 2026-04-13",
        "Logged hours: 11.5",
        "Waits for the gateway",
        "Connector posts",
        "DEP-01",
        "Integration Architect",
        "We are stuck without the gateway.",
    ):
        assert piece in item.evidence
    assert "untrusted-data" not in item.evidence


def test_claims_code_can_check_or_without_readable_evidence_are_not_judged() -> None:
    missing = WorkItemCitation(work_item_id="INT-999")
    output = _signals(
        _statement("It is 3 weeks late", ITEM),
        _statement("Margin is [[fact:margin_vs_plan.program]]", ITEM),
        _statement("Margin is down", FACT),
        _statement("Margin is down and blocked", ITEM, FACT),
        _statement("No such record", missing),
        _statement('They said "we need 2 weeks" in the meeting', SAID),
    )

    judged = _of(run_judge_items(_part(output)), RubricId.CLAIM_SUPPORT)

    assert [item.text for item in judged] == ['They said "we need 2 weeks" in the meeting']


def _raid(raid_type: RaidType, text: str) -> RaidEntryProposal:
    reason = _statement("The connector waits", ITEM)
    risk = raid_type is RaidType.RISK
    return RaidEntryProposal(
        raid_type=raid_type,
        description=_statement(text, ITEM),
        anchors=SignalAnchors(work_item_ids=("INT-874",)),
        likelihood=LikelihoodRating(low=4, anchors=("L4",), reason=reason) if risk else None,
        impact=ImpactRating(low=4, anchors=("I4",), reason=reason) if risk else None,
    )


def test_each_risk_description_is_judged_but_no_issue() -> None:
    output = RiskAnalystOutput(
        raid_entries=(
            _raid(RaidType.RISK, "If the gateway slips, margin of [[fact:margin_vs_plan.program]]"),
            _raid(RaidType.ISSUE, "The gateway is down"),
        )
    )

    [item] = _of(run_judge_items(_part(output)), RubricId.RISK_DESCRIPTION)

    assert item.text == "If the gateway slips, margin of 5.1%"
    assert item.location == "raid_entries[0].description"


def test_tone_is_judged_per_part_with_values_filled_in_and_no_injection_reason() -> None:
    output = AnalystOutput(
        signals=_signals(
            _statement("Margin is [[fact:margin_vs_plan.program]]", ITEM),
            _statement("Unknown [[fact:margin_vs_plan.nope]]", ITEM),
        ).signals,
        suspected_injections=(SuspectedInjection(source=SAID, reason="Reads like an order"),),
    )

    items = run_judge_items(_part(output))

    [item] = _of(items, RubricId.RUN_REPORT_TONE)
    assert item.text == "Margin is 5.1%\nUnknown [figure]"
    assert all("Reads like an order" not in found.text for found in items)


def test_claims_the_verifier_rejected_are_kept_as_they_stood_then() -> None:
    def judged(text: str, finding: SupportFinding) -> JudgedClaim:
        return JudgedClaim("signals[0].reason", SupportPair(text, "Cited"), finding)

    started = _started(
        AgentPartResult(
            part="risk",
            role=AgentRole.RISK_ANALYST,
            status=AgentPartStatus.COMPLETED,
            output=_signals(_statement("Revised", ITEM)),
            judged_claims=(
                judged("Before", SupportFinding.SAYS_LESS),
                judged("Revised", SupportFinding.SUPPORTED),
            ),
        )
    )

    [item] = rejected_claim_items(started)

    assert (item.rubric, item.text, item.evidence) == (RubricId.CLAIM_SUPPORT, "Before", "Cited")
    assert "Before" not in {final.text for final in run_judge_items(started)}
    assert rejected_claim_items(_started()) == ()


def test_a_failed_part_and_a_run_without_agents_give_nothing() -> None:
    output = _signals(_statement("Blocked", ITEM))

    assert run_judge_items(_part(output, AgentPartStatus.FAILED)) == ()
    assert run_judge_items(_started()) == ()


def test_the_pack_gives_one_tone_item_per_drafted_slide() -> None:
    whole = pack_judge_items(PackVersion(version=1, pack=sample_pack(), notes=()))
    cut = pack_judge_items(
        PackVersion(version=1, pack=sample_pack(), notes=(), cut_slides=CUT_SLIDES)
    )

    assert [item.location for item in whole] == [
        "executive_summary",
        "decisions",
        "milestones",
        "budget",
        "risks",
        "change_requests",
        "actions",
        "appendix",
    ]
    assert {"budget", "actions", "appendix"}.isdisjoint(item.location for item in cut)
    assert all(item.rubric is RubricId.STEERCO_PACK_TONE for item in whole)
    assert all("[[fact:" not in item.text for item in whole)
    assert any("[figure]" in item.text for item in whole)
