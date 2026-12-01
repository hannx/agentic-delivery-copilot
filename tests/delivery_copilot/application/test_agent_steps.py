"""Agent steps run under the run's spend cap and stop gracefully at it (FR-44, FR-47)."""

from __future__ import annotations

import logging
import tomllib
from collections.abc import Coroutine, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
import pytest
from pydantic import BaseModel

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig, RunBudget
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.agents.dm_request import DM_REQUEST_RULE
from delivery_copilot.agents.query_tools import NO_SESSION, hours_tool
from delivery_copilot.application.agent_steps import (
    AGENT_CALL_CHECK,
    AgentInputs,
    AgentRunContext,
    AgentStep,
    run_agent_steps,
)
from delivery_copilot.domain.agent_run import AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import (
    RunCost,
    TraceEvent,
    TraceKind,
    Usage,
    summarize_cost,
)
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMCallError,
    LLMPort,
    LLMRequest,
    LLMTimeoutError,
    LLMTurnLimitError,
)

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
RUN_ID = "03-20261201T090000Z"
USAGE = Usage(input_tokens=100, output_tokens=50)


class Finding(BaseModel):
    """A test output schema."""

    text: str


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
        pass  # pragma: no cover  # the runner never flushes


@dataclass
class _ErrorLog:
    entries: list[ErrorLogEntry] = field(default_factory=list)
    fail: bool = False

    def record_error(self, entry: ErrorLogEntry) -> None:
        if self.fail:
            raise StateError("state of Program PRG-ERP failed")
        self.entries.append(entry)

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        return tuple(self.entries)  # pragma: no cover  # the runner only writes


class _Clock:
    def now(self) -> datetime:
        return NOW


def _inputs(config: ProgramConfig, request: str | None = None) -> AgentInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=3, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=request, created_at=NOW, config=config
    )
    return AgentInputs(
        record=record, snapshot=snapshot, config=config, computed=ComputeResult.empty()
    )


def _step(part: str, role: AgentRole) -> AgentStep:
    def build(inputs: AgentInputs) -> LLMRequest[Any]:
        return LLMRequest(
            role=role,
            system_prompt=f"You are the {part} step.",
            user_prompt=f"Week {inputs.record.week}.",
            output_schema=Finding,
        )

    return AgentStep(part=part, role=role, build=build)


STEPS = (
    _step("risk", AgentRole.RISK_ANALYST),
    _step("finance", AgentRole.FINANCE_ANALYST),
    _step("scope", AgentRole.SCOPE_ANALYST),
)


@dataclass
class _Harness:
    config: ProgramConfig
    canned: dict[AgentRole, Sequence[BaseModel | BaseException]] = field(default_factory=dict)
    cost: Decimal | None = Decimal("0.60")
    tracer: _Tracer = field(default_factory=_Tracer)
    error_log: _ErrorLog = field(default_factory=_ErrorLog)
    contexts: list[AgentRunContext] = field(default_factory=list)
    fakes: list[FakeLLM] = field(default_factory=list)
    request: str | None = None

    def factory(self, context: AgentRunContext) -> LLMPort:
        self.contexts.append(context)
        canned = self.canned or {step.role: [Finding(text=step.part)] for step in STEPS}
        fake = FakeLLM(canned, tracer=context.tracer, usage=USAGE, cost_usd=self.cost)
        self.fakes.append(fake)
        return fake

    def run(self, steps: Sequence[AgentStep] = STEPS) -> AgentRunSummary:
        context = AgentRunContext(
            program_id="PRG-ERP",
            run_id=RUN_ID,
            run_folder=Path("runs/PRG-ERP") / RUN_ID,
            tracer=self.tracer,
        )

        async def run() -> AgentRunSummary:
            return await run_agent_steps(
                steps,
                _inputs(self.config, self.request),
                context=context,
                llm_factory=self.factory,
                error_log=self.error_log,
                clock=_Clock(),
            )

        return anyio.run(run)

    def statuses(self, summary: AgentRunSummary) -> list[tuple[str, AgentPartStatus]]:
        return [(part.part, part.status) for part in summary.parts]


def _spent(amount: Decimal | None) -> _Tracer:
    """A tracer that already holds one call costing ``amount`` (None: no cost reported)."""
    event = TraceEvent(
        kind=TraceKind.AGENT_CALL, name="earlier", role="earlier", usage=USAGE, cost_usd=amount
    )
    return _Tracer(events=[event])


def test_all_steps_complete_in_step_order(config: ProgramConfig) -> None:
    harness = _Harness(config)
    summary = harness.run()
    assert harness.statuses(summary) == [
        ("risk", AgentPartStatus.COMPLETED),
        ("finance", AgentPartStatus.COMPLETED),
        ("scope", AgentPartStatus.COMPLETED),
    ]
    assert [part.output for part in summary.parts] == [
        Finding(text="risk"),
        Finding(text="finance"),
        Finding(text="scope"),
    ]
    assert summary.max_budget_usd == Decimal("1.00")
    assert summary.cost.cost_usd == Decimal("1.80")
    assert harness.error_log.entries == []


def test_each_call_gets_an_even_share_of_what_is_left_of_the_cap(config: ProgramConfig) -> None:
    harness = _Harness(config, tracer=_spent(Decimal("0.40")))
    harness.run()
    [fake] = harness.fakes
    assert [request.max_budget_usd for request in fake.requests] == [Decimal("0.20")] * 3


class _Barrier:
    """An LLM whose calls wait until every expected call is in flight, then answer."""

    def __init__(self, expected: int, delays: dict[AgentRole, float] | None = None) -> None:
        self.expected = expected
        self.in_flight = 0
        self.most_in_flight = 0
        self.all_started = anyio.Event()
        self.delays = delays or {}
        self.finished: list[AgentRole] = []

    async def call(self, request: LLMRequest[Any]) -> Any:  # Any: the request's schema
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        if self.in_flight == self.expected:
            self.all_started.set()
        with anyio.fail_after(5):
            await self.all_started.wait()
        await anyio.sleep(self.delays.get(request.role, 0))
        self.in_flight -= 1
        self.finished.append(request.role)
        return Finding(text=request.role.value)


def _run_with(
    config: ProgramConfig, llm: LLMPort, steps: Sequence[AgentStep] = STEPS
) -> AgentRunSummary:
    context = AgentRunContext(
        program_id="PRG-ERP", run_id=RUN_ID, run_folder=Path("runs"), tracer=_Tracer()
    )

    async def run() -> AgentRunSummary:
        return await run_agent_steps(
            steps,
            _inputs(config),
            context=context,
            llm_factory=lambda _: llm,
            error_log=_ErrorLog(),
            clock=_Clock(),
        )

    return anyio.run(run)


def test_the_steps_run_concurrently(config: ProgramConfig) -> None:
    llm = _Barrier(expected=3)
    summary = _run_with(config, llm)
    assert llm.most_in_flight == 3
    assert all(part.status is AgentPartStatus.COMPLETED for part in summary.parts)


def test_results_keep_step_order_not_completion_order(config: ProgramConfig) -> None:
    llm = _Barrier(expected=3, delays={AgentRole.RISK_ANALYST: 0.05})
    summary = _run_with(config, llm)
    assert llm.finished[-1] is AgentRole.RISK_ANALYST
    assert [part.part for part in summary.parts] == ["risk", "finance", "scope"]
    assert summary.parts[0].output == Finding(text="risk_analyst")


def test_no_steps_build_no_model_and_spend_nothing(config: ProgramConfig) -> None:
    harness = _Harness(config)
    summary = harness.run(())
    assert summary.parts == ()
    assert summary.cost.calls == 0
    assert harness.contexts == []


def test_the_factory_gets_the_runs_context_once(config: ProgramConfig) -> None:
    harness = _Harness(config)
    harness.run()
    [context] = harness.contexts
    assert (context.program_id, context.run_id) == ("PRG-ERP", RUN_ID)
    assert context.tracer is harness.tracer


def test_at_the_cap_no_step_runs_and_one_entry_is_written(config: ProgramConfig) -> None:
    harness = _Harness(config, tracer=_spent(Decimal("1.20")))
    summary = harness.run()
    assert harness.statuses(summary) == [
        ("risk", AgentPartStatus.NOT_RUN),
        ("finance", AgentPartStatus.NOT_RUN),
        ("scope", AgentPartStatus.NOT_RUN),
    ]
    [fake] = harness.fakes
    assert fake.requests == []
    [entry] = harness.error_log.entries
    assert entry == ErrorLogEntry(
        program_id="PRG-ERP",
        run_id=RUN_ID,
        error_type=ErrorType.BUDGET_EXHAUSTED,
        found_by="spend_cap",
        caught_by=CaughtBy.CHECK,
        detail=(
            "risk (risk_analyst), finance (finance_analyst), scope (scope_analyst) not run:"
            " spent USD 1.2000 of the USD 1.0000 cap"
        ),
        recorded_at=NOW,
    )


def test_unmeasured_spend_counts_as_the_cap_and_no_step_runs(config: ProgramConfig) -> None:
    harness = _Harness(config, tracer=_spent(None))
    summary = harness.run()
    assert {status for _, status in harness.statuses(summary)} == {AgentPartStatus.NOT_RUN}
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.BUDGET_EXHAUSTED
    assert entry.detail.endswith(
        "not run: the spend could not be measured: 1 agent calls reported no cost"
    )


def test_a_sdk_budget_stop_stops_that_step_and_keeps_the_others(config: ProgramConfig) -> None:
    canned: dict[AgentRole, Sequence[BaseModel | BaseException]] = {
        AgentRole.RISK_ANALYST: [LLMBudgetExceededError("role risk_analyst: budget")],
        AgentRole.FINANCE_ANALYST: [Finding(text="finance")],
        AgentRole.SCOPE_ANALYST: [Finding(text="scope")],
    }
    harness = _Harness(config, canned=canned, cost=Decimal("0.01"))
    summary = harness.run()
    assert harness.statuses(summary) == [
        ("risk", AgentPartStatus.STOPPED_AT_CAP),
        ("finance", AgentPartStatus.COMPLETED),
        ("scope", AgentPartStatus.COMPLETED),
    ]
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.BUDGET_EXHAUSTED
    assert entry.found_by == "sdk_max_budget_usd"
    assert entry.detail == "risk (risk_analyst) stopped at the spend cap during its call"


def test_a_turn_stop_leaves_that_step_incomplete_and_the_others_run(config: ProgramConfig) -> None:
    canned: dict[AgentRole, Sequence[BaseModel | BaseException]] = {
        AgentRole.RISK_ANALYST: [Finding(text="risk")],
        AgentRole.FINANCE_ANALYST: [LLMTurnLimitError("role finance_analyst: turns")],
        AgentRole.SCOPE_ANALYST: [Finding(text="scope")],
    }
    harness = _Harness(config, canned=canned, cost=Decimal("0.01"))
    summary = harness.run()
    assert harness.statuses(summary) == [
        ("risk", AgentPartStatus.COMPLETED),
        ("finance", AgentPartStatus.TURN_LIMIT),
        ("scope", AgentPartStatus.COMPLETED),
    ]
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.TURN_LIMIT_REACHED
    assert entry.found_by == "sdk_max_turns"


def test_a_timed_out_call_has_its_own_status(config: ProgramConfig) -> None:
    canned: dict[AgentRole, Sequence[BaseModel | BaseException]] = {
        AgentRole.RISK_ANALYST: [Finding(text="risk")],
        AgentRole.FINANCE_ANALYST: [LLMTimeoutError("role finance_analyst: timeout")],
        AgentRole.SCOPE_ANALYST: [Finding(text="scope")],
    }
    harness = _Harness(config, canned=canned, cost=Decimal("0.01"))
    summary = harness.run()
    finance = summary.parts[1]
    assert finance.status is AgentPartStatus.TIMED_OUT
    assert finance.status_text == "Stopped: the call timed out"
    assert harness.statuses(summary)[2] == ("scope", AgentPartStatus.COMPLETED)
    assert harness.error_log.entries == []


def test_a_failed_call_fails_its_step_only_and_writes_one_entry_with_its_reason(
    config: ProgramConfig, caplog: pytest.LogCaptureFixture
) -> None:
    reason = "subtype success; API status 401; CLI said: Invalid API key [SECRET]"
    canned: dict[AgentRole, Sequence[BaseModel | BaseException]] = {
        AgentRole.RISK_ANALYST: [Finding(text="risk")],
        AgentRole.FINANCE_ANALYST: [LLMCallError("bad output", detail=reason)],
        AgentRole.SCOPE_ANALYST: [Finding(text="scope")],
    }
    harness = _Harness(config, canned=canned, cost=Decimal("0.01"))
    with caplog.at_level(logging.WARNING):
        summary = harness.run()
    assert harness.statuses(summary)[1] == ("finance", AgentPartStatus.FAILED)
    assert harness.statuses(summary)[2] == ("scope", AgentPartStatus.COMPLETED)
    assert summary.parts[1].detail == reason
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.AGENT_CALL_FAILED
    assert entry.found_by == AGENT_CALL_CHECK
    assert entry.detail == f"finance (finance_analyst) failed: {reason}"
    assert f"agent step finance failed: LLMCallError: {reason}" in caplog.text


def test_a_failed_call_without_a_reason_names_its_error_type(config: ProgramConfig) -> None:
    canned: dict[AgentRole, Sequence[BaseModel | BaseException]] = {
        AgentRole.RISK_ANALYST: [Finding(text="risk")],
        AgentRole.FINANCE_ANALYST: [LLMCallError("bad output")],
        AgentRole.SCOPE_ANALYST: [Finding(text="scope")],
    }
    harness = _Harness(config, canned=canned, cost=Decimal("0.01"))
    summary = harness.run()
    assert summary.parts[1].detail is None
    [entry] = harness.error_log.entries
    assert entry.detail == "finance (finance_analyst) failed: LLMCallError"


def test_a_crashing_call_fails_its_step_only(
    config: ProgramConfig, caplog: pytest.LogCaptureFixture
) -> None:
    canned: dict[AgentRole, Sequence[BaseModel | BaseException]] = {
        AgentRole.RISK_ANALYST: [Finding(text="risk")],
        AgentRole.FINANCE_ANALYST: [RuntimeError("secret detail /Users/x")],
        AgentRole.SCOPE_ANALYST: [Finding(text="scope")],
    }
    harness = _Harness(config, canned=canned, cost=Decimal("0.01"))
    with caplog.at_level(logging.WARNING):
        summary = harness.run()
    assert harness.statuses(summary)[1] == ("finance", AgentPartStatus.FAILED)
    assert harness.statuses(summary)[0] == ("risk", AgentPartStatus.COMPLETED)
    assert "RuntimeError" in caplog.text
    assert "secret detail" not in caplog.text


def test_a_step_whose_build_crashes_fails_and_the_others_run(
    config: ProgramConfig, caplog: pytest.LogCaptureFixture
) -> None:
    def crash(inputs: AgentInputs) -> LLMRequest[Any]:
        raise KeyError("secret record /Users/x")

    broken = AgentStep(part="finance", role=AgentRole.FINANCE_ANALYST, build=crash)
    harness = _Harness(config)
    with caplog.at_level(logging.WARNING):
        summary = harness.run((STEPS[0], broken, STEPS[2]))
    assert harness.statuses(summary) == [
        ("risk", AgentPartStatus.COMPLETED),
        ("finance", AgentPartStatus.FAILED),
        ("scope", AgentPartStatus.COMPLETED),
    ]
    [fake] = harness.fakes
    # The budget is split over the two steps launched.
    assert [request.max_budget_usd for request in fake.requests] == [Decimal("0.50")] * 2
    assert "KeyError" in caplog.text
    assert "secret record" not in caplog.text


def test_an_error_log_failure_is_logged_and_the_run_goes_on(
    config: ProgramConfig, caplog: pytest.LogCaptureFixture
) -> None:
    harness = _Harness(config, tracer=_spent(Decimal("2.00")), error_log=_ErrorLog(fail=True))
    with caplog.at_level(logging.ERROR):
        summary = harness.run()
    assert harness.statuses(summary)[2] == ("scope", AgentPartStatus.NOT_RUN)
    assert "Error Log" in caplog.text


def test_a_step_whose_request_names_another_role_is_refused(config: ProgramConfig) -> None:
    wrong = AgentStep(
        part="risk", role=AgentRole.RISK_ANALYST, build=_step("x", AgentRole.SCOPE_ANALYST).build
    )
    with pytest.raises(ValueError, match="risk"):
        _Harness(config).run((wrong,))


def test_the_dm_request_reaches_every_step_in_its_markers(config: ProgramConfig) -> None:
    harness = _Harness(config)
    harness.request = "Focus on cutover"
    harness.run()
    [fake] = harness.fakes
    assert len(fake.requests) == 3
    for request in fake.requests:
        assert request.user_prompt.endswith("<dm-request>Focus on cutover</dm-request>")
        assert DM_REQUEST_RULE in request.system_prompt


def test_without_a_request_every_step_asks_as_built(config: ProgramConfig) -> None:
    harness = _Harness(config)
    harness.run()
    [fake] = harness.fakes
    assert [request.user_prompt for request in fake.requests] == ["Week 3."] * 3
    assert all("dm-request" not in request.system_prompt for request in fake.requests)


# --- output checks and the query session (Story 3.6) ---


def _checked(results: Sequence[CheckResult]) -> AgentStep:
    def checks(inputs: AgentInputs, output: BaseModel) -> Sequence[CheckResult]:
        assert inputs.record.run_id == RUN_ID
        assert output == Finding(text="finance")
        return results

    plain = _step("finance", AgentRole.FINANCE_ANALYST)
    return AgentStep(part=plain.part, role=plain.role, build=plain.build, checks=checks)


def test_each_failed_output_check_writes_one_entry_and_stays_on_the_part(
    config: ProgramConfig,
) -> None:
    literal = CheckResult.failed(
        "no_literal_numbers", ErrorType.NUMBER_MISMATCH, "literal numbers in: a"
    )
    unknown = CheckResult.failed("fact_ids_known", ErrorType.WRONG_CITATION, "unknown: x.y")
    step = _checked((literal, CheckResult.ok("other"), unknown))
    harness = _Harness(config, canned={AgentRole.FINANCE_ANALYST: [Finding(text="finance")]})

    [part] = harness.run((step,)).parts

    assert part.status is AgentPartStatus.COMPLETED
    assert part.failed_checks == (literal, unknown)
    assert [(e.error_type, e.found_by, e.detail) for e in harness.error_log.entries] == [
        (ErrorType.NUMBER_MISMATCH, "no_literal_numbers", "literal numbers in: a"),
        (ErrorType.WRONG_CITATION, "fact_ids_known", "unknown: x.y"),
    ]


def test_passing_checks_write_nothing(config: ProgramConfig) -> None:
    harness = _Harness(config, canned={AgentRole.FINANCE_ANALYST: [Finding(text="finance")]})
    [part] = harness.run((_checked((CheckResult.ok("a"),)),)).parts
    assert part.failed_checks == ()
    assert harness.error_log.entries == []


def test_checks_do_not_run_on_a_failed_call(config: ProgramConfig) -> None:
    harness = _Harness(config, canned={AgentRole.FINANCE_ANALYST: [LLMCallError("bad")]})
    [part] = harness.run((_checked(()),)).parts
    assert part.status is AgentPartStatus.FAILED
    assert part.failed_checks == ()


class _ToolCallingLLM:
    """Calls the hours tool during the call, as the model would, and keeps its answer."""

    def __init__(self) -> None:
        self.answers: list[str] = []

    async def call(self, request: LLMRequest[Any]) -> Any:  # Any: the request's schema
        result = await hours_tool.handler({"workstream_id": "WS-A"})
        self.answers.append(result["content"][0]["text"])
        return Finding(text="finance")


def test_the_runs_query_session_is_bound_during_the_steps(config: ProgramConfig) -> None:
    llm = _ToolCallingLLM()
    context = AgentRunContext(
        program_id="PRG-ERP", run_id=RUN_ID, run_folder=Path("runs"), tracer=_Tracer()
    )

    async def run() -> AgentRunSummary:
        return await run_agent_steps(
            (_step("finance", AgentRole.FINANCE_ANALYST),),
            _inputs(config),
            context=context,
            llm_factory=lambda _: llm,
            error_log=_ErrorLog(),
            clock=_Clock(),
        )

    anyio.run(run)
    # The session answers (its week has no Work Items); without one the tool says so.
    assert llm.answers == ["dataset work_items did not load"]
    assert NO_SESSION not in llm.answers


def test_at_the_cap_a_step_whose_build_crashed_is_failed_not_not_run(
    config: ProgramConfig,
) -> None:
    def crash(inputs: AgentInputs) -> LLMRequest[Any]:
        raise KeyError("x")

    broken = AgentStep(part="finance", role=AgentRole.FINANCE_ANALYST, build=crash)
    harness = _Harness(config, tracer=_spent(Decimal("1.20")))
    summary = harness.run((STEPS[0], broken))
    assert harness.statuses(summary) == [
        ("risk", AgentPartStatus.NOT_RUN),
        ("finance", AgentPartStatus.FAILED),
    ]
    [entry] = harness.error_log.entries
    assert entry.detail.startswith("risk (risk_analyst) not run:")


def test_requests_are_built_inside_the_runs_query_session(config: ProgramConfig) -> None:
    answers: list[str] = []

    def build(inputs: AgentInputs) -> LLMRequest[Any]:
        # The handler never awaits: step it once, in the build's own context.
        call = hours_tool.handler({"workstream_id": "WS-A"})
        assert isinstance(call, Coroutine)
        try:
            call.send(None)
        except StopIteration as done:
            answers.append(done.value["content"][0]["text"])
        return _step("finance", AgentRole.FINANCE_ANALYST).build(inputs)

    step = AgentStep(part="finance", role=AgentRole.FINANCE_ANALYST, build=build)
    harness = _Harness(config, canned={AgentRole.FINANCE_ANALYST: [Finding(text="finance")]})
    harness.run((step,))
    assert answers == ["dataset work_items did not load"]
