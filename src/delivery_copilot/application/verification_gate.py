"""The verification gate: every analyst Claim checked by code, revised, or kept unverified.

Runs in the Weekly Run once every analyst call has ended and the Signals were merged (AD-1,
AD-7, Story 3.9). For each completed analyst, every Claim of its output (each Statement and
each suspected-injection reason, :func:`analyst_claims`) is checked by the pure domain checks
(:func:`check_claim`, with the step's :class:`ClaimRules`). The Claims that passed and that
code cannot settle (:func:`support_pair`) then go to the support verifier, a model that judges
whether the cited text supports them (Story 3.10). Each failed check of each attempt writes
one Error Log entry, its detail naming the part, the Claim's location and the attempt. A Claim
the verifier could not judge is not sent back; it is kept as unverified with the reason.

Failing Claims go back to the analyst that wrote them, in one revision call per analyst and
round, for at most :data:`MAX_REVISIONS` rounds. Before each round the run's spend is checked
against the cap: at the cap no revision call is made, one ``budget_exhausted`` entry is written
and the Claims stay unverified. A revision call gets what is left of the cap shared evenly by
the analysts being revised; one that fails, times out or stops is recorded as an analyst call
is and ends that analyst's loop. The verifier is called only between rounds, so the spend it
checks is complete. Each round records one ``claim_revision`` trace event per analyst, naming
the attempt, the failing locations and the check names, with each failing Claim's text and
failed checks as its input; once the revised Claims were checked again, one ``claim_recheck``
event names the locations that passed, still fail or could not be checked (or is marked as an
error if the re-check crashed), so the trace alone shows fail, revise and result (Story 7.5).
Code puts each revised Claim in place (:func:`apply_claim_revisions`); every Claim sent back,
revised or left out by the model, is checked again. A Claim still failing is kept in the output
and listed on its step's result as an :class:`UnverifiedClaim`, with its failed checks and why
it was not revised further; a person's name in it is masked (G-1). A check that crashes on the
first pass leaves every Claim of that analyst unverified, never passed.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final

import anyio

from delivery_contracts.analyst_output import AnalystOutput
from delivery_contracts.claim_revision import ClaimRevisionOutput, RevisedClaim
from delivery_copilot.agents.claim_revision import build_claim_revision_request
from delivery_copilot.agents.query_tools import bind_query_session
from delivery_copilot.application.agent_steps import (
    AgentInputs,
    AgentRunContext,
    AgentStep,
    Recorder,
    build_request,
    call_step,
    step_label,
)
from delivery_copilot.application.support_verifier import (
    NOT_CHECKED,
    SupportSession,
    SupportVerifier,
)
from delivery_copilot.domain.agent_run import (
    AgentPartResult,
    AgentPartStatus,
    AgentRunSummary,
    SupportStatus,
)
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_checks import ClaimRecords, check_claim
from delivery_copilot.domain.claim_revision import FailingClaim
from delivery_copilot.domain.claim_support import (
    CITATION_SUPPORT,
    JudgedClaim,
    cited_texts,
    is_only_quote,
    support_pair,
    support_result,
)
from delivery_copilot.domain.claims import (
    Claim,
    UnverifiedClaim,
    analyst_claims,
    apply_claim_revisions,
)
from delivery_copilot.domain.gate_trace import CLAIM_RECHECK_EVENT, CLAIM_REVISION_EVENT
from delivery_copilot.domain.guards import check_spend
from delivery_copilot.domain.people_checks import mask_person_names, no_person_named
from delivery_copilot.domain.query_session import QuerySession
from delivery_copilot.domain.redaction import JsonLike
from delivery_copilot.domain.tracing import TraceEvent, TraceKind
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.state import ErrorLogPort

logger = logging.getLogger(__name__)

MAX_REVISIONS: Final = 2
"""Revision rounds per analyst: a Claim is checked at most three times."""
CAP_NOTE: Final = "not revised: the run's spend cap was reached"
BUILD_NOTE: Final = "not revised: the analyst's request could not be built"
CRASH_NOTE: Final = "not revised further: the revision crashed"
UNCHECKED_NOTE: Final = "not checked: the gate crashed"
MASKED_NOTE: Final = "names masked"
"""Added to the note of an unverified Claim whose person names were masked (G-1)."""
PROVISIONAL_NOTE: Final = "provisional: the model's agreement with the author is not measured yet"
"""Added to the note of a Claim the support verifier rejected, until its agreement is measured."""
ESCAPED_NOTE: Final = (
    f"{NOT_CHECKED}it rejected the Claim, and the revised Claim is one it cannot judge"
)
CALL_NOTE_PREFIX: Final = "not revised further: the revision call ended ("
REVISION_EVENT: Final = CLAIM_REVISION_EVENT
"""The name of a revision round's trace event."""
RECHECK_EVENT: Final = CLAIM_RECHECK_EVENT
"""The name of the trace event recording what a round's re-check found."""


FailedChecks = dict[str, tuple[CheckResult, ...]]
"""The failed checks of each failing Claim, by location."""


@dataclass
class _Analyst:
    """One completed analyst going through the gate; changed as its rounds go."""

    step: AgentStep
    part: AgentPartResult
    output: AnalystOutput
    failing: FailedChecks = field(default_factory=dict)
    not_checked: dict[str, str] = field(default_factory=dict)
    """Why a Claim could not be checked, by location; such a Claim is never sent back."""
    judged: list[JudgedClaim] = field(default_factory=list)
    revised: AnalystOutput | None = None
    """The output with this round's revisions, until they are checked."""
    attempt: int = 1
    revisions: int = 0
    note: str | None = None

    def _note(self, location: str, *, provisional: bool) -> str | None:
        """Why the Claim at ``location`` stays unverified, besides its failed checks."""
        if location in self.not_checked:
            return self.not_checked[location]
        note = self.note
        if note is None:
            rounds = "revision" if self.revisions == 1 else "revisions"
            note = f"still failing after {self.revisions} {rounds}"
        by_model = any(result.check == CITATION_SUPPORT for result in self.failing[location])
        return f"{note}; {PROVISIONAL_NOTE}" if by_model and provisional else note

    def result(self, *, provisional: bool = False) -> AgentPartResult:
        """The step's result with the gated output and its unverified Claims.

        An unverified Claim naming a person is kept with each pool name masked (G-1).
        ``provisional`` says so of each rejection by the support verifier.
        """
        output = self.output
        notes: dict[str, str | None] = {}
        for claim in analyst_claims(output):
            if claim.location not in self.failing and claim.location not in self.not_checked:
                continue
            note = self._note(claim.location, provisional=provisional)
            if not no_person_named(claim.text).passed:
                masked = RevisedClaim(
                    location=claim.location,
                    text=mask_person_names(claim.text),
                    citations=claim.citations,
                )
                output = apply_claim_revisions(output, (masked,), (claim.location,))
                note = f"{note}; {MASKED_NOTE}"
            notes[claim.location] = note
        unverified = tuple(
            UnverifiedClaim(claim, self.failing.get(claim.location, ()), notes[claim.location])
            for claim in analyst_claims(output)
            if claim.location in notes
        )
        return replace(
            self.part,
            output=output,
            unverified_claims=unverified,
            revisions=self.revisions,
            judged_claims=tuple(dict.fromkeys(self.judged)),
        )


@dataclass(frozen=True)
class _Checked:
    """What one pass over some Claims found."""

    failing: FailedChecks
    not_checked: dict[str, str]
    judged: tuple[JudgedClaim, ...]


@dataclass(frozen=True)
class _Gate:
    """What every analyst of the gate shares: the run, its records, model and ports."""

    inputs: AgentInputs
    context: AgentRunContext
    records: ClaimRecords
    recorder: Recorder
    llm: LLMPort
    support: SupportSession | None
    texts: Mapping[str, str]
    """The readable text of each citable record, for the support verifier."""

    async def check(self, analyst: _Analyst, claims: Sequence[Claim]) -> _Checked:
        """Check ``claims`` of ``analyst``, by code then by the model; each failure is logged."""
        part = analyst.step.part
        found: FailedChecks = {}
        for claim in claims:
            results = check_claim(claim, self.records, analyst.step.claim_rules)
            found[claim.location] = tuple(result for result in results if not result.passed)
        passed = [claim for claim in claims if not found[claim.location]]
        judged, not_checked = await self.judge(part, passed)
        not_checked.update(self.escaped(analyst, passed))
        by_location = {claim.location: claim for claim in claims}
        for verdict in judged:
            result = support_result(verdict.finding, by_location[verdict.location])
            if not result.passed:
                found[verdict.location] = (result,)
        failing = {location: failed for location, failed in found.items() if failed}
        for location, failed in failing.items():
            for result in failed:
                detail = f"{part} {location}, attempt {analyst.attempt}: {result.detail}"
                self.recorder.record(replace(result, detail=detail))
        return _Checked(failing, not_checked, judged)

    def escaped(self, analyst: _Analyst, claims: Sequence[Claim]) -> dict[str, str]:
        """Why each Claim the model rejected, and can no longer judge as revised, is unverified.

        A Claim revised to only a quote is left out: code checked the quote.
        """
        rejected = {judged.location for judged in analyst.judged if not judged.finding.supports}
        return {
            claim.location: ESCAPED_NOTE
            for claim in claims
            if claim.location in rejected
            and support_pair(claim, self.texts) is None
            and not is_only_quote(claim.text)
        }

    async def judge(
        self, part: str, claims: Sequence[Claim]
    ) -> tuple[tuple[JudgedClaim, ...], dict[str, str]]:
        """Ask the support verifier about ``claims``: its verdicts, and why one has none."""
        if self.support is None:
            return (), {}
        found = [(claim.location, support_pair(claim, self.texts)) for claim in claims]
        pairs = [(location, pair) for location, pair in found if pair is not None]
        answers = await self.support.judge([pair for _, pair in pairs], part)
        judged = tuple(
            JudgedClaim(location, pair, answers.findings[pair])
            for location, pair in pairs
            if pair in answers.findings
        )
        not_checked = {
            location: answers.not_checked[pair]
            for location, pair in pairs
            if pair in answers.not_checked
        }
        return judged, not_checked

    def trace(self, analyst: _Analyst, failing: Sequence[FailingClaim]) -> None:
        """Record the revision round about to start: what failed goes in as its input."""
        checks = tuple(
            sorted({result.check for failed in analyst.failing.values() for result in failed})
        )
        self.context.tracer.record(
            TraceEvent(
                kind=TraceKind.REVISION,
                name=REVISION_EVENT,
                role=analyst.step.role.value,
                input={
                    "claims": [
                        {
                            "location": item.claim.location,
                            "text": item.claim.text,
                            "failed_checks": _failed_checks(item.failed),
                        }
                        for item in failing
                    ]
                },
                metadata={
                    "part": analyst.step.part,
                    "attempt": analyst.attempt,
                    "locations": tuple(analyst.failing),
                    "checks": checks,
                },
            )
        )

    def trace_recheck(self, analyst: _Analyst, sent_back: Sequence[str], found: _Checked) -> None:
        """Record what the re-check of the Claims at ``sent_back`` found."""
        self.context.tracer.record(
            TraceEvent(
                kind=TraceKind.REVISION,
                name=RECHECK_EVENT,
                role=analyst.step.role.value,
                output={
                    "still_failing": [
                        {"location": location, "failed_checks": _failed_checks(failed)}
                        for location, failed in found.failing.items()
                    ]
                },
                metadata={
                    "part": analyst.step.part,
                    "attempt": analyst.attempt,
                    "passed": tuple(
                        location
                        for location in sent_back
                        if location not in found.failing and location not in found.not_checked
                    ),
                    "still_failing": tuple(found.failing),
                    "not_checked": tuple(found.not_checked),
                },
            )
        )

    def trace_crashed_recheck(self, analyst: _Analyst) -> None:
        """Record that the re-check of ``analyst``'s round crashed: nothing passed."""
        self.context.tracer.record(
            TraceEvent(
                kind=TraceKind.REVISION,
                name=RECHECK_EVENT,
                role=analyst.step.role.value,
                metadata={"part": analyst.step.part, "attempt": analyst.attempt, "passed": ()},
                is_error=True,
                error=CRASH_NOTE,
            )
        )

    async def revise(self, analyst: _Analyst, share: Decimal) -> None:
        """Run one revision round of ``analyst``; any crash ends its loop, never the run."""
        try:
            await self._revise(analyst, share)
        except Exception as error:  # one analyst's crash must not stop the others (NFR-4)
            # Type only: the message could hold source text or a local path.
            logger.warning("revision of %s crashed: %s", analyst.step.part, type(error).__name__)
            analyst.note = CRASH_NOTE

    async def _revise(self, analyst: _Analyst, share: Decimal) -> None:
        step = analyst.step
        request = build_request(step, self.inputs)
        if request is None:
            analyst.note = BUILD_NOTE
            return
        claims = {claim.location: claim for claim in analyst_claims(analyst.output)}
        failing = [FailingClaim(claims[loc], failed) for loc, failed in analyst.failing.items()]
        analyst.attempt += 1
        self.trace(analyst, failing)
        revision = build_claim_revision_request(
            request, failing, attempt=analyst.attempt, max_budget_usd=share
        )
        result = await call_step(
            step, revision, self.llm, self.recorder, label=f"{step_label(step)} revision"
        )
        if result.status is not AgentPartStatus.COMPLETED or not isinstance(
            result.output, ClaimRevisionOutput
        ):
            analyst.note = f"{CALL_NOTE_PREFIX}{result.status_text})"
            return
        analyst.revisions += 1
        analyst.revised = apply_claim_revisions(
            analyst.output, result.output.claims, tuple(analyst.failing)
        )

    async def recheck(self, analyst: _Analyst) -> None:
        """Check the Claims ``analyst`` was sent back; a crash ends its loop, never the run."""
        output, analyst.revised = analyst.revised, None
        if output is None:
            return
        revised = {claim.location: claim for claim in analyst_claims(output)}
        sent_back = tuple(analyst.failing)
        try:
            checked = await self.check(analyst, [revised[loc] for loc in sent_back])
        except Exception as error:  # one analyst's crash must not stop the others (NFR-4)
            # Type only: the message could hold source text or a local path.
            logger.warning("re-check of %s crashed: %s", analyst.step.part, type(error).__name__)
            analyst.note = CRASH_NOTE
            self.trace_crashed_recheck(analyst)
            return
        self.trace_recheck(analyst, sent_back, checked)
        # Only once the re-check returned: text and verdict always belong together.
        analyst.output, analyst.failing = output, checked.failing
        analyst.not_checked.update(checked.not_checked)
        analyst.judged += checked.judged

    async def first_check(self, analyst: _Analyst) -> None:
        """Check every Claim of ``analyst``; a crash keeps every Claim unchecked (NFR-4)."""
        claims = analyst_claims(analyst.output)
        try:
            checked = await self.check(analyst, claims)
        except Exception as error:  # a crashing check must not stop the run (NFR-4)
            # Type only: the message could hold source text or a local path.
            logger.warning("gate check of %s crashed: %s", analyst.step.part, type(error).__name__)
            analyst.not_checked = {claim.location: UNCHECKED_NOTE for claim in claims}
            return
        analyst.failing, analyst.not_checked = checked.failing, checked.not_checked
        analyst.judged += checked.judged


def _failed_checks(failed: Sequence[CheckResult]) -> list[JsonLike]:
    """Each failed check as its name and code-written detail, for a trace event."""
    return [{"check": result.check, "detail": result.detail} for result in failed]


def _gated(agents: AgentRunSummary, steps: Sequence[AgentStep]) -> list[_Analyst]:
    by_part = {step.part: step for step in steps}
    return [
        _Analyst(by_part[part.part], part, part.output)
        for part in agents.parts
        if part.status is AgentPartStatus.COMPLETED
        and isinstance(part.output, AnalystOutput)
        and part.part in by_part
    ]


async def _rounds(gate: _Gate, analysts: Sequence[_Analyst], cap: Decimal) -> None:
    for _ in range(MAX_REVISIONS):
        active = [a for a in analysts if a.failing and a.note is None]
        if not active:
            return
        cost = gate.context.tracer.cost_summary()
        spend = check_spend(cost.cost_usd, cap, cost.calls_without_cost)
        if not spend.passed:
            labels = ", ".join(step_label(a.step) for a in active)
            gate.recorder.record(replace(spend, detail=f"{labels} not revised: {spend.detail}"))
            for analyst in active:
                analyst.note = CAP_NOTE
            return
        share = (cap - cost.cost_usd) / len(active)
        async with anyio.create_task_group() as group:
            for analyst in active:
                group.start_soon(gate.revise, analyst, share)
        for analyst in active:  # one by one: a verifier call then knows the whole spend
            await gate.recheck(analyst)


async def run_verification_gate(  # noqa: PLR0913  # the run, its steps and every port used
    agents: AgentRunSummary,
    steps: Sequence[AgentStep],
    inputs: AgentInputs,
    *,
    context: AgentRunContext,
    llm: LLMPort,
    error_log: ErrorLogPort,
    clock: Clock,
    support_verifier: SupportVerifier | None = None,
) -> AgentRunSummary:
    """Check, revise and gate every completed analyst's Claims; return the gated summary.

    Args:
        agents: The run's agent steps as they ended.
        steps: The run's agent steps, to rebuild an analyst's request for its revisions.
        inputs: What the steps were built from (the run and its computed facts).
        context: The run: identity, folder and tracer.
        llm: The run's guarded LLMPort.
        error_log: Where each failed check is written.
        clock: Gives each entry's time.
        support_verifier: Switches on the model check of Citation support for the Claims that
            passed code's checks; None checks with code only.

    Returns:
        The summary with each gated step's output (revised Claims in place), its unverified
        Claims, revision count and support verdicts, the verifier's standing, and the cost
        summed from the traces after the revisions.
    """
    cap = inputs.config.run_budget.max_budget_usd
    recorder = Recorder(context, error_log, clock)
    gate = _Gate(
        inputs=inputs,
        context=context,
        records=ClaimRecords.from_snapshot(
            inputs.snapshot, inputs.computed.signals, inputs.computed.registry
        ),
        recorder=recorder,
        llm=llm,
        support=None
        if support_verifier is None
        else SupportSession(llm, context.tracer, recorder, cap),
        texts={} if support_verifier is None else cited_texts(inputs.snapshot),
    )
    analysts = _gated(agents, steps)
    with bind_query_session(QuerySession(inputs.snapshot, inputs.computed.registry)):
        for analyst in analysts:
            await gate.first_check(analyst)
        await _rounds(gate, analysts, cap)
    status = None if support_verifier is None else SupportStatus(support_verifier.agreement)
    provisional = status is not None and status.agreement is None
    gated = {a.part.part: a.result(provisional=provisional) for a in analysts}
    return replace(
        agents,
        cost=context.tracer.cost_summary(),
        parts=tuple(gated.get(part.part, part) for part in agents.parts),
        support=status,
    )
