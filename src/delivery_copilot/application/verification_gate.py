"""The verification gate: every analyst Claim checked by code, revised, or kept unverified.

Runs in the Weekly Run once every analyst call has ended and the Signals were merged (AD-1,
AD-7, Story 3.9). For each completed analyst, every Claim of its output (each Statement and
each suspected-injection reason, :func:`analyst_claims`) is checked by the pure domain checks
(:func:`check_claim`, with the step's :class:`ClaimRules`), and by the optional
:class:`SupportVerifier` (Story 3.10) for the Claims that passed them. Each failed check of
each attempt writes one Error Log entry, its detail naming the part, the Claim's location and
the attempt.

Failing Claims go back to the analyst that wrote them, in one revision call per analyst and
round, for at most :data:`MAX_REVISIONS` rounds. Before each round the run's spend is checked
against the cap: at the cap no revision call is made, one ``budget_exhausted`` entry is
written and the Claims stay unverified. A revision call gets what is left of the cap shared
evenly by the analysts being revised; one that fails, times out or stops is recorded as an
analyst call is and ends that analyst's loop. Each round records one ``revision`` trace event
per analyst, naming the attempt, the failing locations and the check names. Code puts each
revised Claim in place (:func:`apply_claim_revisions`); every Claim sent back, revised or
left out by the model, is checked again. A Claim still failing is kept in the output and
listed on its step's result as an :class:`UnverifiedClaim`, with its failed checks and why
it was not revised further; a person's name in it is masked (G-1). A check or verifier that
crashes on the first pass leaves every Claim of that analyst unverified, never passed.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from decimal import Decimal
from typing import Final, Protocol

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
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_checks import ClaimRecords, check_claim
from delivery_copilot.domain.claim_revision import FailingClaim
from delivery_copilot.domain.claims import (
    Claim,
    UnverifiedClaim,
    analyst_claims,
    apply_claim_revisions,
)
from delivery_copilot.domain.guards import check_spend
from delivery_copilot.domain.people_checks import mask_person_names, no_person_named
from delivery_copilot.domain.query_session import QuerySession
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
CALL_NOTE_PREFIX: Final = "not revised further: the revision call ended ("
REVISION_EVENT: Final = "claim_revision"
"""The name of a revision round's trace event."""


class SupportVerifier(Protocol):
    """Judges whether each Claim's Citations support it (Story 3.10); optional for the gate."""

    async def verify(
        self, part: str, claims: Sequence[Claim]
    ) -> Mapping[str, Sequence[CheckResult]]:
        """Return the support check results of ``claims`` of step ``part``, by location."""
        ...


@dataclass
class _Analyst:
    """One completed analyst going through the gate; changed as its rounds go."""

    step: AgentStep
    part: AgentPartResult
    output: AnalystOutput
    failing: dict[str, tuple[CheckResult, ...]] = field(default_factory=dict)
    attempt: int = 1
    revisions: int = 0
    note: str | None = None

    def result(self) -> AgentPartResult:
        """The step's result with the gated output and its unverified Claims.

        An unverified Claim naming a person is kept with each pool name masked (G-1).
        """
        note = self.note
        if note is None and self.failing:
            rounds = "revision" if self.revisions == 1 else "revisions"
            note = f"still failing after {self.revisions} {rounds}"
        output = self.output
        named = set()
        for claim in analyst_claims(output):
            if claim.location in self.failing and not no_person_named(claim.text).passed:
                masked = RevisedClaim(
                    location=claim.location,
                    text=mask_person_names(claim.text),
                    citations=claim.citations,
                )
                output = apply_claim_revisions(output, (masked,), (claim.location,))
                named.add(claim.location)
        claims = {claim.location: claim for claim in analyst_claims(output)}
        unverified = tuple(
            UnverifiedClaim(
                claims[location],
                failed,
                f"{note}; {MASKED_NOTE}" if location in named else note,
            )
            for location, failed in self.failing.items()
        )
        return replace(
            self.part, output=output, unverified_claims=unverified, revisions=self.revisions
        )


@dataclass(frozen=True)
class _Gate:
    """What every analyst of the gate shares: the run, its records, model and ports."""

    inputs: AgentInputs
    context: AgentRunContext
    records: ClaimRecords
    recorder: Recorder
    llm: LLMPort
    verifier: SupportVerifier | None

    async def check(
        self, analyst: _Analyst, claims: Sequence[Claim]
    ) -> dict[str, tuple[CheckResult, ...]]:
        """Check ``claims`` of ``analyst``; each failure writes one entry. Returns the failing."""
        part = analyst.step.part
        failing: dict[str, tuple[CheckResult, ...]] = {}
        passing: list[Claim] = []
        for claim in claims:
            results = check_claim(claim, self.records, analyst.step.claim_rules)
            failed = tuple(result for result in results if not result.passed)
            if failed:
                failing[claim.location] = failed
            else:
                passing.append(claim)
        if self.verifier is not None and passing:
            verdicts = await self.verifier.verify(part, passing)
            for claim in passing:
                failed = tuple(r for r in verdicts.get(claim.location, ()) if not r.passed)
                if failed:
                    failing[claim.location] = failed
        order = [claim.location for claim in claims]
        failing = {location: failing[location] for location in order if location in failing}
        for location, failed in failing.items():
            for result in failed:
                detail = f"{part} {location}, attempt {analyst.attempt}: {result.detail}"
                self.recorder.record(replace(result, detail=detail))
        return failing

    def trace(self, analyst: _Analyst) -> None:
        """Record the revision round about to start as one ``revision`` trace event."""
        checks = tuple(
            sorted({result.check for failed in analyst.failing.values() for result in failed})
        )
        self.context.tracer.record(
            TraceEvent(
                kind=TraceKind.REVISION,
                name=REVISION_EVENT,
                role=analyst.step.role.value,
                metadata={
                    "part": analyst.step.part,
                    "attempt": analyst.attempt,
                    "locations": tuple(analyst.failing),
                    "checks": checks,
                },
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
        self.trace(analyst)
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
        output = apply_claim_revisions(analyst.output, result.output.claims, tuple(analyst.failing))
        revised = {claim.location: claim for claim in analyst_claims(output)}
        failing_now = await self.check(analyst, [revised[loc] for loc in analyst.failing])
        # Only once the re-check returned: text and verdict always belong together.
        analyst.output, analyst.failing = output, failing_now

    async def first_check(self, analyst: _Analyst) -> None:
        """Check every Claim of ``analyst``; a crash keeps every Claim unchecked (NFR-4)."""
        claims = analyst_claims(analyst.output)
        try:
            analyst.failing = await self.check(analyst, claims)
        except Exception as error:  # a crashing check must not stop the run (NFR-4)
            # Type only: the message could hold source text or a local path.
            logger.warning("gate check of %s crashed: %s", analyst.step.part, type(error).__name__)
            analyst.failing = {claim.location: () for claim in claims}
            analyst.note = UNCHECKED_NOTE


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
        support_verifier: Judges Citation support of the Claims that passed code's checks.

    Returns:
        The summary with each gated step's output (revised Claims in place), its unverified
        Claims and revision count, and the cost summed from the traces after the revisions.
    """
    cap = inputs.config.run_budget.max_budget_usd
    gate = _Gate(
        inputs=inputs,
        context=context,
        records=ClaimRecords.from_snapshot(
            inputs.snapshot, inputs.computed.signals, inputs.computed.registry
        ),
        recorder=Recorder(context, error_log, clock),
        llm=llm,
        verifier=support_verifier,
    )
    analysts = _gated(agents, steps)
    with bind_query_session(QuerySession(inputs.snapshot, inputs.computed.registry)):
        for analyst in analysts:
            await gate.first_check(analyst)
        await _rounds(gate, analysts, cap)
    gated = {analyst.part.part: analyst.result() for analyst in analysts}
    return replace(
        agents,
        cost=context.tracer.cost_summary(),
        parts=tuple(gated.get(part.part, part) for part in agents.parts),
    )
