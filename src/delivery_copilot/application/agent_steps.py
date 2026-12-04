"""Run a Weekly Run's agent steps in parallel under the run's spend cap (FR-44, FR-47, AD-7).

Each step's request is built first, in step order, with the DM's request (if any) appended
in its markers (FR-9). A build that crashes leaves its step ``failed``. Then the spend so far
is read from the run's traces (FR-54) and checked against the cap from config: at the cap
(or with a call that reported no cost, so the spend is unknown: fail closed) no step runs,
every step that was built is ``not run`` and one ``budget_exhausted`` entry is written.
Otherwise the steps launched run concurrently, each call getting an even share of what is
left of the cap; the run-level hook still reads the summed trace cost. Results are kept in
step order, never in completion order. A step stopped by the SDK for its budget or turn
limit, that timed out, failed or crashed, is recorded as a status and the other steps'
results are kept; nothing here raises for a model failure, so the code-only part of the run
is always kept (NFR-4).

A step's output is checked afterwards by the verification gate (Story 3.9, AD-7), with the
step's :class:`ClaimRules`; the gate rebuilds the step's request (:func:`build_request`) and
makes its revision calls through :func:`call_step`, so a revision call's stop or failure is
recorded exactly as a step's. The run's :class:`QuerySession` is bound around the steps
(their builds included), so a fact a query tool registers during a call is in the run's
Fact Registry before the gate checks it.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Final, Protocol

import anyio

from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.agents.dm_request import with_dm_request
from delivery_copilot.agents.query_tools import bind_query_session
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult, error_log_entry
from delivery_copilot.domain.claim_checks import ClaimRules
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.guards import check_spend
from delivery_copilot.domain.query_session import QuerySession
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMError,
    LLMPort,
    LLMRequest,
    LLMTimeoutError,
    LLMTurnLimitError,
)
from delivery_copilot.ports.state import ErrorLogPort
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

SDK_BUDGET_STOP: Final = "sdk_max_budget_usd"
SDK_TURN_STOP: Final = "sdk_max_turns"
AGENT_CALL_CHECK: Final = "agent_call"
"""The check named in the Error Log entry of a failed agent call."""


@dataclass(frozen=True)
class AgentInputs:
    """What an agent step builds its request from: the run and its computed facts."""

    record: RunRecord
    snapshot: WeekSnapshot
    config: ProgramConfig
    computed: ComputeResult


@dataclass(frozen=True)
class AgentStep:
    """One agent call of the run.

    Attributes:
        part: The part of the run the step does, named on the Run Report.
        role: The agent role that makes the call; the request must name it.
        build: Builds the call's request from the run's inputs.
        claim_rules: How the verification gate checks the numbers of its Claims.
    """

    part: str
    role: AgentRole
    # Any: each step asks for its own output schema.
    build: Callable[[AgentInputs], LLMRequest[Any]]
    claim_rules: ClaimRules = field(default_factory=ClaimRules)


@dataclass(frozen=True)
class AgentRunContext:
    """The run the agent calls belong to: identity, folder and tracer."""

    program_id: str
    run_id: str
    run_folder: Path
    tracer: TracePort


LLMFactory = Callable[[AgentRunContext], LLMPort]
"""Builds the run's guarded LLMPort once its run ID, folder and tracer exist."""


class CheckRecorder(Protocol):
    """Keeps the failed checks of agent calls."""

    def record(self, result: CheckResult) -> None:
        """Keep the failed ``result``."""
        ...


@dataclass(frozen=True)
class Recorder:
    """Writes the failed checks of one run's agent calls to its Error Log."""

    context: AgentRunContext
    error_log: ErrorLogPort
    clock: Clock

    def record(self, result: CheckResult) -> None:
        """Write the failed ``result`` as one Error Log entry; a write failure is logged."""
        entry = error_log_entry(
            result,
            program_id=self.context.program_id,
            run_id=self.context.run_id,
            recorded_at=self.clock.now(),
        )
        try:
            self.error_log.record_error(entry)
        except StateError as error:
            # Error type only: the message could hold a local path.
            logger.error("could not write the Error Log: %s", type(error).__name__)


def step_label(step: AgentStep) -> str:
    """The step as Error Log details name it: its part and its role."""
    return f"{step.part} ({step.role.value})"


async def call_step(
    step: AgentStep,
    request: LLMRequest[Any],
    llm: LLMPort,
    recorder: CheckRecorder,
    *,
    label: str | None = None,
) -> AgentPartResult:
    """Make one call of ``step`` and return its result; stops and failures become statuses.

    ``label`` names the call in Error Log details; the step's label if None.
    """
    name = step_label(step) if label is None else label
    try:
        output = await llm.call(request)
    except LLMBudgetExceededError:
        recorder.record(
            CheckResult.failed(
                SDK_BUDGET_STOP,
                ErrorType.BUDGET_EXHAUSTED,
                f"{name} stopped at the spend cap during its call",
            )
        )
        return AgentPartResult(step.part, step.role, AgentPartStatus.STOPPED_AT_CAP)
    except LLMTurnLimitError:
        recorder.record(
            CheckResult.failed(
                SDK_TURN_STOP,
                ErrorType.TURN_LIMIT_REACHED,
                f"{name} stopped at its turn limit",
            )
        )
        return AgentPartResult(step.part, step.role, AgentPartStatus.TURN_LIMIT)
    except LLMTimeoutError:
        logger.warning("agent step %s timed out", step.part)
        return AgentPartResult(step.part, step.role, AgentPartStatus.TIMED_OUT)
    except LLMError as error:
        # The detail is the adapter's redacted, cut reason (subtype, CLI text, exit code).
        kind = type(error).__name__
        reason = kind if error.detail is None else f"{kind}: {error.detail}"
        logger.warning("agent step %s failed: %s", step.part, reason)
        recorder.record(
            CheckResult.failed(
                AGENT_CALL_CHECK,
                ErrorType.AGENT_CALL_FAILED,
                f"{name} failed: {error.detail or kind}",
            )
        )
        return AgentPartResult(step.part, step.role, AgentPartStatus.FAILED, detail=error.detail)
    return AgentPartResult(step.part, step.role, AgentPartStatus.COMPLETED, output)


def build_request(step: AgentStep, inputs: AgentInputs) -> LLMRequest[Any] | None:
    """Build the step's request with the DM's request; None when the build crashed.

    Raises:
        ValueError: If the request names a role other than the step's.
    """
    try:
        request = step.build(inputs)
    except Exception as error:  # one broken step must not stop the others (NFR-4)
        # Type only: the message could hold source text or a local path.
        logger.warning("agent step %s could not be built: %s", step.part, type(error).__name__)
        return None
    if request.role is not step.role:
        msg = f"step {step.part} is for {step.role.value} but asks as {request.role.value}"
        raise ValueError(msg)
    return with_dm_request(request, inputs.record.request)


@dataclass(frozen=True)
class _Runner:
    """What every concurrent step of a run shares: its model and recorder."""

    llm: LLMPort
    recorder: Recorder

    async def run(
        self, step: AgentStep, request: LLMRequest[Any], sink: list[AgentPartResult]
    ) -> None:
        """Call one step; any crash becomes ``failed``, the other steps go on."""
        try:
            result = await call_step(step, request, self.llm, self.recorder)
        except Exception as error:  # a crashing step must not cancel the others (NFR-4)
            # Type only: the message could hold source text or a local path.
            logger.warning("agent step %s crashed: %s", step.part, type(error).__name__)
            result = AgentPartResult(step.part, step.role, AgentPartStatus.FAILED)
        sink.append(result)


async def run_agent_steps(  # noqa: PLR0913  # the steps, the run and every port they use
    steps: Sequence[AgentStep],
    inputs: AgentInputs,
    *,
    context: AgentRunContext,
    llm_factory: LLMFactory,
    error_log: ErrorLogPort,
    clock: Clock,
) -> AgentRunSummary:
    """Run ``steps`` concurrently under the run's spend cap and return what happened.

    Raises:
        ValueError: If a step's request names a role other than the step's.
    """
    cap = inputs.config.run_budget.max_budget_usd
    recorder = Recorder(context, error_log, clock)
    if not steps:
        return AgentRunSummary(max_budget_usd=cap, cost=context.tracer.cost_summary(), parts=())
    llm = llm_factory(context)
    sinks: list[list[AgentPartResult]] = [[] for _ in steps]
    runner = _Runner(llm, recorder)
    with bind_query_session(QuerySession(inputs.snapshot, inputs.computed.registry)):
        requests = [build_request(step, inputs) for step in steps]
        for step, request, sink in zip(steps, requests, sinks, strict=True):
            if request is None:
                sink.append(AgentPartResult(step.part, step.role, AgentPartStatus.FAILED))
        built = [(s, r, k) for s, r, k in zip(steps, requests, sinks, strict=True) if r is not None]
        cost = context.tracer.cost_summary()
        spend = check_spend(cost.cost_usd, cap, cost.calls_without_cost)
        if not spend.passed:
            labels = ", ".join(step_label(step) for step, _, _ in built)
            recorder.record(replace(spend, detail=f"{labels} not run: {spend.detail}"))
            for step, _, sink in built:
                sink.append(AgentPartResult(step.part, step.role, AgentPartStatus.NOT_RUN))
            built = []
        share = (cap - cost.cost_usd) / len(built) if built else cap
        async with anyio.create_task_group() as group:
            for step, request, sink in built:
                group.start_soon(runner.run, step, replace(request, max_budget_usd=share), sink)
    return AgentRunSummary(
        max_budget_usd=cap,
        cost=context.tracer.cost_summary(),
        parts=tuple(sink[0] for sink in sinks),
    )
