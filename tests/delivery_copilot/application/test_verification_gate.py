"""The verification gate: check every Claim, revise, or keep it unverified (Story 3.9).

The I/O matrix of the story, with the seed 42 week 7 meeting in which the Integration
Architect (P-018) says the Tax API sentence (U06) and the Process Owner (P-002) speaks just
before (U05). The model is the fake LLM: its canned outputs are the analysts' revisions.
"""

from __future__ import annotations

import tomllib
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
import pytest
from fake_support_verifier import FakeVerdicts
from pydantic import BaseModel

from delivery_contracts.boundary import ValidationResult
from delivery_contracts.claim_revision import ClaimRevisionOutput, RevisedClaim
from delivery_contracts.error_log import ErrorLogEntry, ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig, RunBudget
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation, WorkItemCitation
from delivery_contracts.support_verifier import (
    ClaimVerdict,
    SupportAgreement,
    SupportFinding,
    SupportVerdicts,
)
from delivery_contracts.transcripts import Transcript
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.agents.claim_revision import CLAIM_REVISION_RULE
from delivery_copilot.application import verification_gate
from delivery_copilot.application.agent_steps import AgentInputs, AgentRunContext, AgentStep
from delivery_copilot.application.support_verifier import (
    SupportAnswers,
    SupportSession,
    SupportVerifier,
)
from delivery_copilot.application.verification_gate import (
    CAP_NOTE,
    CRASH_NOTE,
    MAX_REVISIONS,
    RECHECK_EVENT,
    REVISION_EVENT,
    run_verification_gate,
)
from delivery_copilot.domain.agent_run import (
    AgentPartResult,
    AgentPartStatus,
    AgentRunSummary,
    SupportStatus,
)
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_checks import ClaimRecords, ClaimRules, check_claim
from delivery_copilot.domain.claim_support import SupportPair
from delivery_copilot.domain.claims import Claim
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, TraceEvent, TraceKind, Usage, summarize_cost
from delivery_copilot.domain.untrusted_text import mark_week_text
from delivery_copilot.ports.llm import LLMCallError, LLMRequest

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
RUN_ID = "07-20261201T090000Z"
TAX_QUOTE = "If the Tax API gateway isn't up by Wednesday, we're stuck."
U05, U06 = "TR-07-3-U05", "TR-07-3-U06"
OWNER, ARCHITECT = "P-002", "P-018"
LOCATION = "raid_entries[0].description"
TRANSCRIPT = Transcript.model_validate(
    {
        "transcript_id": "TR-07-3",
        "week": 7,
        "held_at": datetime(2026, 4, 14, 15, tzinfo=UTC),
        "participants": [
            {"speaker_id": ARCHITECT, "role": "Integration Architect"},
            {"speaker_id": OWNER, "role": "Process Owner"},
        ],
        "utterances": [
            {
                "utterance_id": U05,
                "speaker_id": OWNER,
                "text": "If the tax reports aren't out by Wednesday, we're stuck.",
            },
            {"utterance_id": U06, "speaker_id": ARCHITECT, "text": TAX_QUOTE},
        ],
    }
)


def _said(utterance_id: str, speaker_id: str) -> UtteranceCitation:
    return UtteranceCitation(utterance_id=utterance_id, speaker_id=speaker_id)


MISATTRIBUTED = _said(U06, OWNER)
RIGHT = _said(U06, ARCHITECT)


def _risk(*citations: Citation, text: str = f'"{TAX_QUOTE}"') -> RiskAnalystOutput:
    statement = {"text": text, "basis": "fact", "citations": [c.model_dump() for c in citations]}
    reason = {"text": "The gateway is late", "basis": "inference"}
    return RiskAnalystOutput.model_validate(
        {
            "raid_entries": [
                {
                    "raid_type": "Risk",
                    "description": statement,
                    "anchors": {"utterance_ids": [U06]},
                    "likelihood": {"low": 4, "anchors": ["L4"], "reason": reason},
                    "impact": {"low": 3, "anchors": ["I3"], "reason": reason},
                }
            ]
        }
    )


def _revision(*citations: Citation, text: str = f'"{TAX_QUOTE}"') -> ClaimRevisionOutput:
    return ClaimRevisionOutput(
        claims=(RevisedClaim(location=LOCATION, text=text, citations=citations),)
    )


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        loaded = ProgramConfig.model_validate(tomllib.load(file))
    return loaded.model_copy(update={"run_budget": RunBudget(max_budget_usd=Decimal("1.00"))})


@dataclass
class _Tracer:
    events: list[TraceEvent] = field(default_factory=list)

    def record(self, event: TraceEvent) -> None:
        self.events.append(event)

    def cost_summary(self) -> RunCost:
        return summarize_cost(self.events)

    def flush(self) -> None:
        pass  # pragma: no cover  # the gate never flushes

    def revisions(self) -> list[TraceEvent]:
        return [event for event in self.events if event.name == REVISION_EVENT]

    def rechecks(self) -> list[TraceEvent]:
        return [event for event in self.events if event.name == RECHECK_EVENT]


@dataclass
class _ErrorLog:
    entries: list[ErrorLogEntry] = field(default_factory=list)

    def record_error(self, entry: ErrorLogEntry) -> None:
        self.entries.append(entry)

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        return tuple(self.entries)  # pragma: no cover  # the gate only writes


class _Clock:
    def now(self) -> datetime:
        return NOW


def _inputs(config: ProgramConfig, request: str | None = None) -> AgentInputs:
    snapshot = mark_week_text(
        WeekSnapshot(
            program_id="PRG-ERP",
            week=7,
            datasets={"transcripts": ValidationResult(valid=(TRANSCRIPT,), quarantined=())},
            gaps=(),
        )
    )
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=request, created_at=NOW, config=config
    )
    return AgentInputs(
        record=record, snapshot=snapshot, config=config, computed=ComputeResult.empty()
    )


def _step(part: str, role: AgentRole, schema: type[BaseModel]) -> AgentStep:
    def build(inputs: AgentInputs) -> LLMRequest[Any]:
        return LLMRequest(
            role=role,
            system_prompt=f"You are the {part} step.",
            user_prompt=f"Week {inputs.record.week}.",
            output_schema=schema,
        )

    return AgentStep(part=part, role=role, build=build)


RISK_STEP = _step("risk", AgentRole.RISK_ANALYST, RiskAnalystOutput)
SCOPE_STEP = _step("scope", AgentRole.SCOPE_ANALYST, ScopeAnalystOutput)


def _part(output: BaseModel | None, step: AgentStep = RISK_STEP, **changes: Any) -> AgentPartResult:
    status = changes.pop("status", AgentPartStatus.COMPLETED)
    return AgentPartResult(step.part, step.role, status, output, **changes)


@dataclass
class _Gate:
    config: ProgramConfig
    canned: dict[AgentRole, Any] = field(default_factory=dict)
    tracer: _Tracer = field(default_factory=_Tracer)
    error_log: _ErrorLog = field(default_factory=_ErrorLog)
    request: str | None = None
    verifier: SupportVerifier | None = None
    fake: FakeLLM | None = None

    def run(
        self, *parts: AgentPartResult, steps: Sequence[AgentStep] = (RISK_STEP, SCOPE_STEP)
    ) -> AgentRunSummary:
        self.fake = FakeLLM(
            self.canned, tracer=self.tracer, usage=Usage(), cost_usd=Decimal("0.10")
        )
        context = AgentRunContext(
            program_id="PRG-ERP", run_id=RUN_ID, run_folder=Path("runs"), tracer=self.tracer
        )
        agents = AgentRunSummary(
            max_budget_usd=Decimal("1.00"), cost=self.tracer.cost_summary(), parts=parts
        )
        fake = self.fake

        async def gate() -> AgentRunSummary:
            return await run_verification_gate(
                agents,
                steps,
                _inputs(self.config, self.request),
                context=context,
                llm=fake,
                error_log=self.error_log,
                clock=_Clock(),
                support_verifier=self.verifier,
            )

        return anyio.run(gate)

    def requests(self) -> list[LLMRequest[Any]]:
        assert self.fake is not None
        return self.fake.requests

    def found(self) -> list[tuple[ErrorType, str]]:
        return [(entry.error_type, entry.found_by) for entry in self.error_log.entries]


def _spent(amount: str) -> _Tracer:
    tracer = _Tracer()
    tracer.record(
        TraceEvent(kind=TraceKind.AGENT_CALL, name="risk_analyst", cost_usd=Decimal(amount))
    )
    return tracer


def test_the_tax_api_misattribution_is_sent_back_and_kept_unverified(
    config: ProgramConfig,
) -> None:
    repeat = _revision(MISATTRIBUTED)
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [repeat, repeat]})

    [part] = gate.run(_part(_risk(MISATTRIBUTED))).parts

    assert MAX_REVISIONS == 2
    assert part.revisions == 2
    assert gate.found() == [(ErrorType.WRONG_SPEAKER, "speaker_ids_match")] * 3
    entries = gate.error_log.entries
    assert [e.source_refs for e in entries] == [(U06, OWNER, ARCHITECT)] * 3
    assert [e.detail.split(":", 1)[0] for e in entries] == [
        f"risk {LOCATION}, attempt {attempt}" for attempt in (1, 2, 3)
    ]
    [unverified] = part.unverified_claims
    assert unverified.claim.location == LOCATION
    assert unverified.reason == (
        f"speaker_ids_match: utterance {U06} was said by Speaker ID {ARCHITECT},"
        f" not Speaker ID {OWNER}; still failing after 2 revisions"
    )
    # Each round: one revision event naming the attempt, the location and the check.
    revisions = gate.tracer.revisions()
    assert [e.metadata for e in revisions] == [
        {
            "part": "risk",
            "attempt": attempt,
            "locations": (LOCATION,),
            "checks": ("speaker_ids_match",),
        }
        for attempt in (2, 3)
    ]
    assert all(e.role == "risk_analyst" for e in revisions)
    # What failed goes in: the Claim's text and each failed check with its detail.
    speaker = f"utterance {U06} was said by Speaker ID {ARCHITECT}, not Speaker ID {OWNER}"
    assert [e.input for e in revisions] == [
        {
            "claims": [
                {
                    "location": LOCATION,
                    "text": f'"{TAX_QUOTE}"',
                    "failed_checks": [{"check": "speaker_ids_match", "detail": speaker}],
                }
            ]
        }
    ] * 2
    # Each re-check says what passed; the last one lists the Claim as still failing.
    rechecks = gate.tracer.rechecks()
    assert [(e.kind, e.role) for e in rechecks] == [(TraceKind.REVISION, "risk_analyst")] * 2
    assert [e.metadata for e in rechecks] == [
        {
            "part": "risk",
            "attempt": attempt,
            "passed": (),
            "still_failing": (LOCATION,),
            "not_checked": (),
        }
        for attempt in (2, 3)
    ]
    assert rechecks[-1].output == {
        "still_failing": [
            {
                "location": LOCATION,
                "failed_checks": [{"check": "speaker_ids_match", "detail": speaker}],
            }
        ]
    }


def test_a_quote_cited_to_the_wrong_utterance_fails_quotes_match(config: ProgramConfig) -> None:
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [LLMCallError("down")]})

    [part] = gate.run(_part(_risk(_said(U05, OWNER)))).parts

    assert gate.found()[0] == (ErrorType.WRONG_SPEAKER, "quotes_match")
    assert gate.error_log.entries[0].source_refs == (U06, ARCHITECT)
    assert part.unverified_claims[0].failed[0].check == "quotes_match"


def test_an_unknown_citation_fails_citations_exist(config: ProgramConfig) -> None:
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [LLMCallError("down")]})

    gate.run(_part(_risk(WorkItemCitation(work_item_id="INT-999"), text="Blocked")))

    assert gate.found()[0] == (ErrorType.WRONG_CITATION, "citations_exist")
    assert gate.error_log.entries[0].source_refs == ("INT-999",)


def test_a_claim_fixed_on_revision_is_replaced_and_verified(config: ProgramConfig) -> None:
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)]})

    [part] = gate.run(_part(_risk(MISATTRIBUTED))).parts

    assert part.revisions == 1
    assert part.unverified_claims == ()
    assert isinstance(part.output, RiskAnalystOutput)
    assert part.output.raid_entries[0].description.citations == (RIGHT,)
    assert gate.found() == [(ErrorType.WRONG_SPEAKER, "speaker_ids_match")]
    assert len(gate.tracer.revisions()) == 1
    # The trace alone shows fail, revise, result: revision, the revision call, re-check.
    assert [(e.kind, e.name) for e in gate.tracer.events] == [
        (TraceKind.REVISION, REVISION_EVENT),
        (TraceKind.AGENT_CALL, "risk_analyst"),
        (TraceKind.REVISION, RECHECK_EVENT),
    ]
    [recheck] = gate.tracer.rechecks()
    assert recheck.metadata == {
        "part": "risk",
        "attempt": 2,
        "passed": (LOCATION,),
        "still_failing": (),
        "not_checked": (),
    }
    assert recheck.output == {"still_failing": []}


def test_at_the_cap_no_revision_is_made_and_the_claim_stays_unverified(
    config: ProgramConfig,
) -> None:
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)]}, tracer=_spent("1.00"))

    [part] = gate.run(_part(_risk(MISATTRIBUTED))).parts

    assert gate.requests() == []
    assert gate.found() == [
        (ErrorType.WRONG_SPEAKER, "speaker_ids_match"),
        (ErrorType.BUDGET_EXHAUSTED, "spend_cap"),
    ]
    assert gate.error_log.entries[1].detail.startswith("risk (risk_analyst) not revised: spent")
    assert part.revisions == 0
    [unverified] = part.unverified_claims
    assert unverified.note == CAP_NOTE == "not revised: the run's spend cap was reached"
    assert unverified.reason.endswith(f"; {CAP_NOTE}")
    assert gate.tracer.revisions() == []
    assert gate.tracer.rechecks() == []


def test_a_failed_revision_call_is_logged_and_ends_the_loop(config: ProgramConfig) -> None:
    error = LLMCallError("bad", detail="no JSON")
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [error, _revision(RIGHT)]})

    [part] = gate.run(_part(_risk(MISATTRIBUTED))).parts

    assert gate.found() == [
        (ErrorType.WRONG_SPEAKER, "speaker_ids_match"),
        (ErrorType.AGENT_CALL_FAILED, "agent_call"),
    ]
    assert gate.error_log.entries[1].detail == "risk (risk_analyst) revision failed: no JSON"
    assert len(gate.requests()) == 1  # the loop ended: no second round
    assert gate.tracer.rechecks() == []  # nothing came back to check
    assert part.revisions == 0
    [unverified] = part.unverified_claims
    assert unverified.note == (
        "not revised further: the revision call ended (Failed: the agent call did not complete)"
    )


def test_clean_outputs_make_no_revision_call(config: ProgramConfig) -> None:
    gate = _Gate(config)
    clean = _part(_risk(RIGHT))

    summary = gate.run(clean, _part(ScopeAnalystOutput(), SCOPE_STEP))

    assert gate.requests() == []
    assert gate.error_log.entries == []
    assert [(p.revisions, p.unverified_claims) for p in summary.parts] == [(0, ()), (0, ())]
    assert summary.parts[0].output == clean.output


def test_the_revision_request_is_the_analysts_own_with_the_rule_and_the_claims(
    config: ProgramConfig,
) -> None:
    gate = _Gate(
        config, canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)]}, request="Focus on cutover"
    )
    gate.run(_part(_risk(MISATTRIBUTED)))

    [request] = gate.requests()
    assert request.role is AgentRole.RISK_ANALYST
    assert request.output_schema is ClaimRevisionOutput
    assert request.system_prompt.endswith(CLAIM_REVISION_RULE)
    assert request.user_prompt.startswith(
        "Week 7.\n\n<dm-request>Focus on cutover</dm-request>\n\n<claim-revision>"
    )
    assert f'"location": "{LOCATION}"' in request.user_prompt
    # A single analyst being revised gets all that is left of the cap.
    assert request.max_budget_usd == Decimal("1.00")


def test_two_analysts_are_revised_together_and_share_what_is_left(config: ProgramConfig) -> None:
    scope = ScopeAnalystOutput.model_validate(
        {
            "cr_candidates": [
                {
                    "source_type": "Transcript phrase",
                    "description": {
                        "text": "Nell asks for more",
                        "basis": "fact",
                        "citations": [RIGHT.model_dump()],
                    },
                }
            ]
        }
    )
    scope_fix = ClaimRevisionOutput(
        claims=(
            RevisedClaim(
                location="cr_candidates[0].description", text="More is asked", citations=(RIGHT,)
            ),
        )
    )
    gate = _Gate(
        config,
        canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)], AgentRole.SCOPE_ANALYST: [scope_fix]},
        tracer=_spent("0.40"),
    )

    summary = gate.run(_part(_risk(MISATTRIBUTED)), _part(scope, SCOPE_STEP))

    assert [p.revisions for p in summary.parts] == [1, 1]
    assert [r.max_budget_usd for r in gate.requests()] == [Decimal("0.30")] * 2
    assert (ErrorType.PERSON_NAMED, "no_person_named") in gate.found()
    assert summary.cost.calls == 3  # the analysts' call and both revisions


def test_a_claim_the_model_left_out_stays_as_it_was(config: ProgramConfig) -> None:
    gate = _Gate(
        config, canned={AgentRole.RISK_ANALYST: [ClaimRevisionOutput(), ClaimRevisionOutput()]}
    )
    original = _risk(MISATTRIBUTED)

    [part] = gate.run(_part(original)).parts

    assert part.output == original
    assert part.revisions == 2
    assert len(part.unverified_claims) == 1


def test_steps_that_did_not_complete_or_are_not_gated_are_kept_as_they_are(
    config: ProgramConfig,
) -> None:
    gate = _Gate(config)
    failed = _part(None, status=AgentPartStatus.FAILED)
    other = AgentPartResult(
        "other", AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED, _risk(RIGHT)
    )

    summary = gate.run(failed, other)

    assert summary.parts == (failed, other)
    assert gate.error_log.entries == []


def test_a_request_that_cannot_be_rebuilt_ends_the_loop(config: ProgramConfig) -> None:
    def crash(inputs: AgentInputs) -> LLMRequest[Any]:
        raise KeyError("x")

    broken = AgentStep(part="risk", role=AgentRole.RISK_ANALYST, build=crash)
    gate = _Gate(config)

    [part] = gate.run(_part(_risk(MISATTRIBUTED)), steps=(broken,)).parts

    assert gate.requests() == []
    assert part.unverified_claims[0].note == "not revised: the analyst's request could not be built"


def test_a_crash_while_revising_ends_that_analysts_loop(config: ProgramConfig) -> None:
    # A revision of the wrong schema makes the fake raise a non-LLM error after the call.
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)]})
    gate.canned[AgentRole.RISK_ANALYST] = [RuntimeError("boom")]

    [part] = gate.run(_part(_risk(MISATTRIBUTED))).parts

    assert part.unverified_claims[0].note == "not revised further: the revision crashed"


OWN_WORDS = "The gateway holds up the work"
REASONS = ("raid_entries[0].likelihood.reason", "raid_entries[0].impact.reason")
PROVISIONAL = "provisional: the model's agreement with the author is not measured yet"


def _verifier(**findings: SupportFinding) -> dict[AgentRole, Any]:
    """The fake verifier: ``own`` is its finding on the Claim in own words."""
    return {AgentRole.SUPPORT_VERIFIER: FakeVerdicts({OWN_WORDS: findings["own"]})}


def test_a_supported_claim_is_verified_without_a_revision(config: ProgramConfig) -> None:
    gate = _Gate(config, canned=_verifier(own=SupportFinding.SUPPORTED), verifier=SupportVerifier())

    summary = gate.run(_part(_risk(RIGHT, text=OWN_WORDS)))

    [part] = summary.parts
    assert (part.revisions, part.unverified_claims, gate.error_log.entries) == (0, (), [])
    [judged] = part.judged_claims
    assert (judged.location, judged.finding) == (LOCATION, SupportFinding.SUPPORTED)
    assert judged.pair.text == OWN_WORDS
    assert TAX_QUOTE in judged.pair.evidence
    assert summary.support == SupportStatus(agreement=None)
    assert summary.cost.calls == 1


def test_an_unsupported_claim_is_revised_twice_then_kept_unverified_as_provisional(
    config: ProgramConfig,
) -> None:
    revisions = [_revision(RIGHT, text=f"{OWN_WORDS} {word}") for word in ("now", "today")]
    other = FakeVerdicts(default=SupportFinding.OTHER_SUBJECT)
    gate = _Gate(
        config,
        canned={AgentRole.RISK_ANALYST: revisions, AgentRole.SUPPORT_VERIFIER: other},
        verifier=SupportVerifier(),
    )

    [part] = gate.run(_part(_risk(RIGHT, text=OWN_WORDS))).parts

    assert part.revisions == 2
    assert gate.found() == [(ErrorType.UNSUPPORTED_CLAIM, "citation_support")] * 3
    assert [entry.detail for entry in gate.error_log.entries] == [
        f"risk {LOCATION}, attempt {attempt}: the cited text is about another subject"
        for attempt in (1, 2, 3)
    ]
    [unverified] = part.unverified_claims
    assert unverified.claim.text == f"{OWN_WORDS} today"
    assert unverified.reason == (
        "citation_support: the cited text is about another subject;"
        f" still failing after 2 revisions; {PROVISIONAL}"
    )
    assert [judged.pair.text for judged in part.judged_claims] == [
        OWN_WORDS,
        f"{OWN_WORDS} now",
        f"{OWN_WORDS} today",
    ]
    # The analyst is told what to fix, not how far the verifier is trusted.
    assert all("provisional" not in request.user_prompt for request in gate.requests())


def test_with_a_measured_agreement_the_reason_is_not_provisional(config: ProgramConfig) -> None:
    agreement = SupportAgreement(
        verifier_version="v", compared=24, agreed=20, unsupported=6, caught=4
    )
    gate = _Gate(
        config,
        canned=_verifier(own=SupportFinding.SAYS_LESS),
        verifier=SupportVerifier(agreement),
    )

    summary = gate.run(_part(_risk(RIGHT, text=OWN_WORDS)))

    assert "provisional" not in summary.parts[0].unverified_claims[0].reason
    assert summary.support == SupportStatus(agreement=agreement)


def test_a_claim_fixed_after_a_support_verdict_is_verified(config: ProgramConfig) -> None:
    fixed = "The work waits for the gateway"
    verdicts = FakeVerdicts(
        {OWN_WORDS: SupportFinding.SAYS_OPPOSITE, fixed: SupportFinding.SUPPORTED}
    )
    gate = _Gate(
        config,
        canned={
            AgentRole.RISK_ANALYST: [_revision(RIGHT, text=fixed)],
            AgentRole.SUPPORT_VERIFIER: verdicts,
        },
        verifier=SupportVerifier(),
    )

    [part] = gate.run(_part(_risk(RIGHT, text=OWN_WORDS))).parts

    assert (part.revisions, part.unverified_claims) == (1, ())
    # Spend is settled before each verifier call: it never runs beside a revision.
    assert [request.role for request in gate.requests()] == [
        AgentRole.SUPPORT_VERIFIER,
        AgentRole.RISK_ANALYST,
        AgentRole.SUPPORT_VERIFIER,
    ]


@pytest.mark.parametrize(
    "escape",
    [
        _revision(RIGHT, FactCitation(fact_id="margin.x"), text=OWN_WORDS),
        _revision(RIGHT, text=f"{OWN_WORDS} [[fact:margin.x]]"),
    ],
    ids=["fact citation", "fact token"],
)
def test_a_rejected_claim_cannot_escape_the_model_by_citing_a_fact(
    config: ProgramConfig, monkeypatch: pytest.MonkeyPatch, escape: ClaimRevisionOutput
) -> None:
    def passed(*_: object) -> tuple[CheckResult, ...]:
        return (CheckResult.ok("code"),)  # the fact is known: code has nothing to object

    monkeypatch.setattr(verification_gate, "check_claim", passed)
    gate = _Gate(
        config,
        canned={
            AgentRole.RISK_ANALYST: [escape],
            **_verifier(own=SupportFinding.OTHER_SUBJECT),
        },
        verifier=SupportVerifier(),
    )

    [part] = gate.run(_part(_risk(RIGHT, text=OWN_WORDS))).parts

    assert part.revisions == 1
    [unverified] = part.unverified_claims
    assert unverified.failed == ()
    assert unverified.reason == (
        "not checked by the model: it rejected the Claim, and the revised Claim is one it"
        " cannot judge"
    )


def test_a_rejected_claim_revised_to_a_quote_is_verified_by_code(config: ProgramConfig) -> None:
    gate = _Gate(
        config,
        canned={
            AgentRole.RISK_ANALYST: [_revision(RIGHT)],
            **_verifier(own=SupportFinding.OTHER_SUBJECT),
        },
        verifier=SupportVerifier(),
    )

    [part] = gate.run(_part(_risk(RIGHT, text=OWN_WORDS))).parts

    assert (part.revisions, part.unverified_claims) == (1, ())


def test_a_revised_claim_whose_second_verdict_fails_is_not_checked_and_not_sent_back(
    config: ProgramConfig,
) -> None:
    rejected = SupportVerdicts(
        verdicts=(ClaimVerdict(claim_id="C1", finding=SupportFinding.SAYS_LESS),)
    )
    gate = _Gate(
        config,
        canned={
            AgentRole.RISK_ANALYST: [_revision(RIGHT, text="Work waits")] * 2,
            AgentRole.SUPPORT_VERIFIER: [rejected, LLMCallError("down")],
        },
        verifier=SupportVerifier(),
    )

    [part] = gate.run(_part(_risk(RIGHT, text=OWN_WORDS))).parts

    assert part.revisions == 1
    [unverified] = part.unverified_claims
    assert (unverified.claim.text, unverified.failed) == ("Work waits", ())
    assert unverified.reason.startswith("not checked by the model: the call ended")
    [recheck] = gate.tracer.rechecks()
    assert (recheck.metadata["passed"], recheck.metadata["not_checked"]) == ((), (LOCATION,))


def test_analysts_revised_together_are_rechecked_one_after_the_other(
    config: ProgramConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps: list[str] = []

    async def judge(
        session: SupportSession, pairs: Sequence[SupportPair], part: str
    ) -> SupportAnswers:
        steps.append(f"{part} starts")
        await anyio.sleep(0.001)
        steps.append(f"{part} ends")
        return SupportAnswers(dict.fromkeys(pairs, SupportFinding.SUPPORTED), {})

    monkeypatch.setattr(SupportSession, "judge", judge)
    twin = _step("twin", AgentRole.RISK_ANALYST, RiskAnalystOutput)
    gate = _Gate(
        config,
        canned={AgentRole.RISK_ANALYST: [_revision(RIGHT, text=OWN_WORDS)] * 2},
        verifier=SupportVerifier(),
    )

    summary = gate.run(
        _part(_risk(MISATTRIBUTED)), _part(_risk(MISATTRIBUTED), twin), steps=(RISK_STEP, twin)
    )

    assert [part.revisions for part in summary.parts] == [1, 1]
    assert steps == ["risk starts", "risk ends", "twin starts", "twin ends"] * 2


def test_claims_code_settles_never_reach_the_model(config: ProgramConfig) -> None:
    gate = _Gate(
        config,
        canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)]},
        verifier=SupportVerifier(),
    )

    # A quote only, uncited reasons; the first text fails a code check.
    gate.run(_part(_risk(MISATTRIBUTED)))

    assert [request.role for request in gate.requests()] == [AgentRole.RISK_ANALYST]


def test_a_failed_verifier_call_shows_the_claim_as_not_checked_and_sends_nothing_back(
    config: ProgramConfig,
) -> None:
    gate = _Gate(
        config,
        canned={AgentRole.SUPPORT_VERIFIER: [LLMCallError("bad", detail="no JSON")]},
        verifier=SupportVerifier(),
    )

    [part] = gate.run(_part(_risk(RIGHT, text=OWN_WORDS))).parts

    assert len(gate.requests()) == 1
    assert gate.found() == [(ErrorType.AGENT_CALL_FAILED, "agent_call")]
    [unverified] = part.unverified_claims
    assert unverified.failed == ()
    assert unverified.reason == (
        "not checked by the model: the call ended (Failed: the agent call did not complete)"
    )
    assert part.judged_claims == ()


def test_at_the_cap_claims_are_not_checked_with_one_entry_for_all_analysts(
    config: ProgramConfig,
) -> None:
    gate = _Gate(
        config,
        canned=_verifier(own=SupportFinding.SUPPORTED),
        verifier=SupportVerifier(),
        tracer=_spent("1.00"),
    )
    twin = _step("twin", AgentRole.RISK_ANALYST, RiskAnalystOutput)

    summary = gate.run(
        _part(_risk(RIGHT, text=OWN_WORDS)),
        _part(_risk(RIGHT, text=OWN_WORDS), twin),
        steps=(RISK_STEP, twin),
    )

    assert gate.requests() == []
    assert gate.found() == [(ErrorType.BUDGET_EXHAUSTED, "spend_cap")]
    assert [part.unverified_claims[0].note for part in summary.parts] == [
        "not checked by the model: the run's spend cap was reached"
    ] * 2


def _crash_on(monkeypatch: pytest.MonkeyPatch, call: int) -> None:
    """Make the code check of one Claim crash on its ``call``-th use."""
    calls = iter(range(1, 1000))

    def check(claim: Claim, records: ClaimRecords, rules: ClaimRules) -> tuple[CheckResult, ...]:
        if next(calls) == call:
            raise RuntimeError("check down")
        return check_claim(claim, records, rules)

    monkeypatch.setattr(verification_gate, "check_claim", check)


def test_a_crash_in_the_first_check_keeps_every_claim_unchecked_not_passed(
    config: ProgramConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _crash_on(monkeypatch, 1)
    gate = _Gate(config)

    [part] = gate.run(_part(_risk(RIGHT))).parts

    assert gate.requests() == []
    assert [u.claim.location for u in part.unverified_claims] == [LOCATION, *REASONS]
    assert all(u.failed == () for u in part.unverified_claims)
    assert {u.reason for u in part.unverified_claims} == {"not checked: the gate crashed"}


def test_a_claim_naming_a_person_is_masked_even_when_the_gate_crashed(
    config: ProgramConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _crash_on(monkeypatch, 1)

    [part] = _Gate(config).run(_part(_risk(RIGHT, text="Nell disagrees"))).parts

    unverified = part.unverified_claims[0]
    assert unverified.claim.text == "[PERSON] disagrees"
    assert unverified.reason == "not checked: the gate crashed; names masked"


def test_a_crash_in_the_recheck_keeps_the_text_and_its_verdict_together(
    config: ProgramConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    _crash_on(monkeypatch, 4)  # after the three Claims of the first check
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)]})
    original = _risk(MISATTRIBUTED)

    [part] = gate.run(_part(original)).parts

    assert part.output == original  # the revised text was never put in place
    [unverified] = part.unverified_claims
    assert unverified.claim.citations == (MISATTRIBUTED,)
    assert unverified.failed[0].check == "speaker_ids_match"
    assert unverified.note == "not revised further: the revision crashed"
    # The trace says the re-check crashed, not that the round ended before it.
    [recheck] = gate.tracer.rechecks()
    assert (recheck.is_error, recheck.error) == (True, CRASH_NOTE)
    assert recheck.metadata == {"part": "risk", "attempt": 2, "passed": ()}


def test_an_unverified_claim_naming_a_person_is_kept_with_the_name_masked(
    config: ProgramConfig,
) -> None:
    named = _risk(RIGHT, text="Nell and the Integration Architect disagree")
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [ClaimRevisionOutput()] * 2})

    [part] = gate.run(_part(named), steps=(RISK_STEP,)).parts

    [unverified] = part.unverified_claims
    assert unverified.claim.text == "[PERSON] and the Integration Architect disagree"
    assert unverified.failed[0].check == "no_person_named"
    assert unverified.note == "still failing after 2 revisions; names masked"
    assert isinstance(part.output, RiskAnalystOutput)
    assert part.output.raid_entries[0].description.text == unverified.claim.text
    assert part.output.raid_entries[0].description.citations == (RIGHT,)
    assert all("Nell" not in e.detail for e in gate.error_log.entries)


def test_the_cap_reached_after_round_one_stops_round_two(config: ProgramConfig) -> None:
    # The analysts spent 0.95 of 1.00; the first revision costs 0.10 and fixes nothing.
    gate = _Gate(
        config,
        canned={AgentRole.RISK_ANALYST: [_revision(MISATTRIBUTED), _revision(RIGHT)]},
        tracer=_spent("0.95"),
    )

    [part] = gate.run(_part(_risk(MISATTRIBUTED))).parts

    assert len(gate.requests()) == 1
    assert part.revisions == 1
    assert gate.found()[-1] == (ErrorType.BUDGET_EXHAUSTED, "spend_cap")
    assert part.unverified_claims[0].note == CAP_NOTE


def test_an_unmeasurable_spend_stops_revisions(config: ProgramConfig) -> None:
    tracer = _Tracer()
    tracer.record(TraceEvent(kind=TraceKind.AGENT_CALL, name="risk_analyst", cost_usd=None))
    gate = _Gate(config, canned={AgentRole.RISK_ANALYST: [_revision(RIGHT)]}, tracer=tracer)

    [part] = gate.run(_part(_risk(MISATTRIBUTED))).parts

    assert gate.requests() == []
    assert gate.found()[-1] == (ErrorType.BUDGET_EXHAUSTED, "spend_cap")
    assert "could not be measured" in gate.error_log.entries[-1].detail
    assert part.unverified_claims[0].note == CAP_NOTE


def test_one_revision_is_written_in_the_singular() -> None:
    from delivery_copilot.application.verification_gate import _Analyst  # noqa: PLC0415

    output = _risk(MISATTRIBUTED)
    wrong = CheckResult.failed("speaker_ids_match", ErrorType.WRONG_SPEAKER, "said by P-018")
    analyst = _Analyst(RISK_STEP, _part(output), output, {LOCATION: (wrong,)}, revisions=1)

    [unverified] = analyst.result().unverified_claims
    assert unverified.note == "still failing after 1 revision"
