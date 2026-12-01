"""Run a Weekly Run's agent steps under the run's spend cap (FR-44, FR-47, AD-7).

Steps run one after another (Story 3.8 makes them parallel). Before each step the spend
so far is read from the run's traces (FR-54) and checked against the cap from config; the
call gets what is left of the cap. If a call reported no cost, the spend is unknown and the
cap counts as reached (fail closed). At the cap the run stops gracefully: the step and every
later step are ``not run`` and one ``budget_exhausted`` entry is written. A step stopped by
the SDK for its budget or turn limit, or that fails, is recorded; nothing here raises for a
model failure, so the code-only part of the run is always kept (NFR-4).

A step may declare output checks (Story 3.6). They run after its call completed; each
failed check writes one Error Log entry and is kept on the step's result, where the Run
Report decides what to withhold. The run's :class:`QuerySession` is bound around the steps,
so a fact a query tool registers during a call is in the run's Fact Registry before the
checks run.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Final

from pydantic import BaseModel

from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.agents.query_tools import bind_query_session
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult, error_log_entry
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
    LLMTurnLimitError,
)
from delivery_copilot.ports.state import ErrorLogPort
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

SDK_BUDGET_STOP: Final = "sdk_max_budget_usd"
SDK_TURN_STOP: Final = "sdk_max_turns"


@dataclass(frozen=True)
class AgentInputs:
    """What an agent step builds its request from: the run and its computed facts."""

    record: RunRecord
    snapshot: WeekSnapshot
    config: ProgramConfig
    computed: ComputeResult


OutputChecks = Callable[[AgentInputs, BaseModel], Sequence[CheckResult]]
"""Checks a step's validated output against the run; returns every check's result."""


@dataclass(frozen=True)
class AgentStep:
    """One agent call of the run.

    Attributes:
        part: The part of the run the step does, named on the Run Report.
        role: The agent role that makes the call; the request must name it.
        build: Builds the call's request from the run's inputs.
        checks: Checks of the completed call's output, if any.
    """

    part: str
    role: AgentRole
    # Any: each step asks for its own output schema.
    build: Callable[[AgentInputs], LLMRequest[Any]]
    checks: OutputChecks | None = None


@dataclass(frozen=True)
class AgentRunContext:
    """The run the agent calls belong to: identity, folder and tracer."""

    program_id: str
    run_id: str
    run_folder: Path
    tracer: TracePort


LLMFactory = Callable[[AgentRunContext], LLMPort]
"""Builds the run's guarded LLMPort once its run ID, folder and tracer exist."""


@dataclass(frozen=True)
class _Recorder:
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


def _label(step: AgentStep) -> str:
    return f"{step.part} ({step.role.value})"


async def _call(
    step: AgentStep, request: LLMRequest[Any], llm: LLMPort, recorder: _Recorder
) -> AgentPartResult:
    """Make one step's call and return its result; stops and failures become statuses."""
    try:
        output = await llm.call(request)
    except LLMBudgetExceededError:
        recorder.record(
            CheckResult.failed(
                SDK_BUDGET_STOP,
                ErrorType.BUDGET_EXHAUSTED,
                f"{_label(step)} stopped at the spend cap during its call",
            )
        )
        return AgentPartResult(step.part, step.role, AgentPartStatus.STOPPED_AT_CAP)
    except LLMTurnLimitError:
        recorder.record(
            CheckResult.failed(
                SDK_TURN_STOP,
                ErrorType.TURN_LIMIT_REACHED,
                f"{_label(step)} stopped at its turn limit",
            )
        )
        return AgentPartResult(step.part, step.role, AgentPartStatus.TURN_LIMIT)
    except LLMError as error:
        logger.warning("agent step %s failed: %s", step.part, type(error).__name__)
        return AgentPartResult(step.part, step.role, AgentPartStatus.FAILED)
    return AgentPartResult(step.part, step.role, AgentPartStatus.COMPLETED, output)


def _check(
    step: AgentStep, result: AgentPartResult, inputs: AgentInputs, recorder: _Recorder
) -> AgentPartResult:
    """Run the step's output checks on a completed call; each failure writes one entry."""
    if step.checks is None or result.output is None:
        return result
    failed = tuple(check for check in step.checks(inputs, result.output) if not check.passed)
    for check in failed:
        recorder.record(check)
    return replace(result, failed_checks=failed)


async def run_agent_steps(  # noqa: PLR0913  # the steps, the run and every port they use
    steps: Sequence[AgentStep],
    inputs: AgentInputs,
    *,
    context: AgentRunContext,
    llm_factory: LLMFactory,
    error_log: ErrorLogPort,
    clock: Clock,
) -> AgentRunSummary:
    """Run ``steps`` in order under the run's spend cap and return what happened.

    Raises:
        ValueError: If a step's request names a role other than the step's.
    """
    cap = inputs.config.run_budget.max_budget_usd
    recorder = _Recorder(context, error_log, clock)
    llm = llm_factory(context) if steps else None
    parts: list[AgentPartResult] = []
    stopped = False
    with bind_query_session(QuerySession(inputs.snapshot, inputs.computed.registry)):
        for step in steps:
            if stopped or llm is None:
                parts.append(AgentPartResult(step.part, step.role, AgentPartStatus.NOT_RUN))
                continue
            cost = context.tracer.cost_summary()
            spent = cost.cost_usd
            spend = check_spend(spent, cap, cost.calls_without_cost)
            if not spend.passed:
                recorder.record(replace(spend, detail=f"{_label(step)} not run: {spend.detail}"))
                stopped = True
                parts.append(AgentPartResult(step.part, step.role, AgentPartStatus.NOT_RUN))
                continue
            request = step.build(inputs)
            if request.role is not step.role:
                msg = f"step {step.part} is for {step.role.value} but asks as {request.role.value}"
                raise ValueError(msg)
            result = await _call(step, replace(request, max_budget_usd=cap - spent), llm, recorder)
            stopped = result.status is AgentPartStatus.STOPPED_AT_CAP
            parts.append(_check(step, result, inputs, recorder))
    return AgentRunSummary(
        max_budget_usd=cap, cost=context.tracer.cost_summary(), parts=tuple(parts)
    )
