"""Bootstrap wires LLMPort for live, record and replay runs (AD-14, FR-67)."""

from __future__ import annotations

import asyncio
import inspect
from collections.abc import Awaitable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    HookMatcher,
    McpSdkServerConfig,
    SdkMcpTool,
    create_sdk_mcp_server,
    tool,
)
from claude_agent_sdk.types import HookEvent
from pydantic import BaseModel

from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
)
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters import llm_claude_sdk
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.llm_recording import (
    CallRecordStore,
    RecordedToolCall,
    RecordingLLM,
    ReplayLLM,
    tool_journal,
)
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.bootstrap.llm import LLMMode, build_guarded_llm, build_llm_port
from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.domain.tracing import TraceKind
from delivery_copilot.ports.llm import LLMRequest, ReplayMissError


class Answer(BaseModel):
    """A test output schema."""

    text: str


REQUEST = LLMRequest(
    role=AgentRole.RISK_ANALYST, system_prompt="sys", user_prompt="go", output_schema=Answer
)


def _uses_product_runtime(port: ClaudeSdkLLM) -> None:
    options = port.build_options(REQUEST)
    assert options.plugins == [{"type": "local", "path": str(AGENT_RUNTIME_DIR)}]
    assert Path(str(options.cwd)) == AGENT_RUNTIME_DIR


def test_live_mode_is_the_sdk_adapter_on_the_product_runtime(tmp_path: Path) -> None:
    port = build_llm_port("live", tmp_path)
    assert isinstance(port, ClaudeSdkLLM)
    _uses_product_runtime(port)


def test_record_mode_wraps_the_sdk_adapter(tmp_path: Path) -> None:
    port = build_llm_port("record", tmp_path)
    assert isinstance(port, RecordingLLM)
    assert isinstance(port.inner, ClaudeSdkLLM)
    _uses_product_runtime(port.inner)


def test_replay_mode_reads_the_recordings_dir(tmp_path: Path) -> None:
    port = build_llm_port("replay", tmp_path)
    assert isinstance(port, ReplayLLM)
    with pytest.raises(ReplayMissError, match="risk_analyst"):
        asyncio.run(port.call(REQUEST))


def test_unknown_mode_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="demo"):
        build_llm_port("demo", tmp_path)  # type: ignore[arg-type]  # proving runtime check


# Any: SDK tool handlers take and return untyped JSON-like dicts.
@tool("get_facts", "Return facts.", {})
async def get_facts(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": []}


@pytest.mark.parametrize("mode", ["live", "record"])
def test_custom_roles_and_tools_reach_the_sdk_adapter(mode: LLMMode, tmp_path: Path) -> None:
    # The test toolbox holds only fake tools, so no role keeps a product tool.
    roles = {
        role: settings.model_copy(update={"allowed_tools": (), "subagents": {}})
        for role, settings in DEFAULT_MODEL_ROLES.roles.items()
    }
    roles[AgentRole.RISK_ANALYST] = ModelRoleSettings(
        model="claude-opus-5-5", effort="max", allowed_tools=("get_facts",)
    )
    port = build_llm_port(
        mode,
        tmp_path,
        roles=ModelRoles(roles=roles),
        tools=(get_facts,),
    )
    adapter = port.inner if isinstance(port, RecordingLLM) else port
    assert isinstance(adapter, ClaudeSdkLLM)
    options = adapter.build_options(REQUEST)
    assert options.model == "claude-opus-5-5"
    assert options.effort == "max"
    assert options.allowed_tools == ["mcp__copilot__get_facts"]


@pytest.mark.parametrize("mode", ["live", "record"])
def test_tracer_reaches_the_sdk_adapter(
    mode: LLMMode, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registered: list[SdkMcpTool[Any]] = []

    def spy(
        name: str, version: str = "1.0.0", tools: list[SdkMcpTool[Any]] | None = None
    ) -> McpSdkServerConfig:
        registered.extend(tools or [])
        return create_sdk_mcp_server(name, version, tools)

    monkeypatch.setattr(llm_claude_sdk, "create_sdk_mcp_server", spy)
    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools())
    # The test toolbox holds only fake tools, so no role keeps a product tool.
    roles = {
        role: settings.model_copy(update={"allowed_tools": (), "subagents": {}})
        for role, settings in DEFAULT_MODEL_ROLES.roles.items()
    }
    roles[AgentRole.RISK_ANALYST] = ModelRoleSettings(
        model="claude-opus-5-5", effort="max", allowed_tools=("get_facts",)
    )
    port = build_llm_port(
        mode, tmp_path, roles=ModelRoles(roles=roles), tools=(get_facts,), tracer=tracer
    )
    adapter = port.inner if isinstance(port, RecordingLLM) else port
    assert isinstance(adapter, ClaudeSdkLLM)
    adapter.build_options(REQUEST)
    [registered_tool] = registered
    _run_tool(registered_tool.handler({}))
    assert [event.name for event in sink.events] == ["get_facts"]


# Any: SDK tool handlers return untyped JSON-like dicts.
def _run_tool(awaitable: Awaitable[dict[str, Any]]) -> dict[str, Any]:
    async def wait() -> dict[str, Any]:
        return await awaitable

    return asyncio.run(wait())


# --- guarded LLMPort per run (Story 3.2) ---


def test_the_default_toolbox_is_the_product_tools(tmp_path: Path) -> None:
    assert inspect.signature(build_llm_port).parameters["tools"].default is PRODUCT_TOOLS


def test_hooks_and_timeout_reach_the_sdk_adapter(tmp_path: Path) -> None:
    seen: list[AgentRole] = []

    def hooks(role: AgentRole) -> dict[HookEvent, list[HookMatcher]]:
        seen.append(role)
        return {}

    port = build_llm_port("live", tmp_path, hooks=hooks, call_timeout_seconds=30)
    assert isinstance(port, ClaudeSdkLLM)
    assert port.call_timeout_seconds == 30
    port.build_options(REQUEST)
    assert seen == [AgentRole.RISK_ANALYST]


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    return load_program_config(repo_root / "config" / "programs", "PRG-ERP")


class _Clock:
    def now(self) -> datetime:
        return datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _context(tmp_path: Path, tracer: RunTracer) -> AgentRunContext:
    run_id = "03-20261201T090000Z"
    return AgentRunContext(
        program_id="PRG-ERP",
        run_id=run_id,
        run_folder=tmp_path / "runs" / "PRG-ERP" / run_id,
        tracer=tracer,
    )


def test_the_guarded_port_denies_a_tool_off_the_list_into_the_runs_error_log(
    tmp_path: Path, config: ProgramConfig
) -> None:
    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools())
    state = SqliteState(tmp_path / "runs")
    context = _context(tmp_path, tracer)
    port = build_guarded_llm(
        context,
        config=config,
        state=state,
        clock=_Clock(),
        mode="live",
        recordings_dir=tmp_path / "recordings",
    )
    assert isinstance(port, ClaudeSdkLLM)
    assert port.call_timeout_seconds == config.run_budget.call_timeout_seconds
    options = port.build_options(REQUEST)
    assert options.max_turns == config.model_roles.settings(AgentRole.RISK_ANALYST).max_turns
    assert options.hooks is not None
    [matcher] = options.hooks["PreToolUse"]
    [callback] = matcher.hooks
    hook_input: Any = {
        "session_id": "s1",
        "transcript_path": "",
        "cwd": "",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "ls"},
        "tool_use_id": "tu-1",
    }

    async def decide() -> dict[str, Any]:
        return dict(await callback(hook_input, "tu-1", {"signal": None}))

    output = asyncio.run(decide())
    assert output["hookSpecificOutput"]["permissionDecision"] == "deny"
    [entry] = state.error_log("PRG-ERP", context.run_id)
    assert entry.error_type is ErrorType.TOOL_NOT_ALLOWED
    assert [event.kind for event in sink.events] == [TraceKind.HOOK_DECISION]


def test_the_guarded_port_in_record_mode_wraps_the_guarded_adapter(
    tmp_path: Path, config: ProgramConfig
) -> None:
    tracer = RunTracer(InMemoryTraceSink(), Redactor.from_name_pools())
    port = build_guarded_llm(
        _context(tmp_path, tracer),
        config=config,
        state=SqliteState(tmp_path / "runs"),
        clock=_Clock(),
        mode="record",
        recordings_dir=tmp_path / "recordings",
    )
    assert isinstance(port, RecordingLLM)
    assert isinstance(port.inner, ClaudeSdkLLM)
    assert port.inner.build_options(REQUEST).hooks is not None


# --- the demo's recording (Story 7.1) ---


def _spy_tools(monkeypatch: pytest.MonkeyPatch) -> list[SdkMcpTool[Any]]:
    registered: list[SdkMcpTool[Any]] = []

    def spy(
        name: str, version: str = "1.0.0", tools: list[SdkMcpTool[Any]] | None = None
    ) -> McpSdkServerConfig:
        registered.extend(tools or [])
        return create_sdk_mcp_server(name, version, tools)

    monkeypatch.setattr(llm_claude_sdk, "create_sdk_mcp_server", spy)
    return registered


def _risk_roles() -> ModelRoles:
    roles = {
        role: settings.model_copy(update={"allowed_tools": (), "subagents": {}})
        for role, settings in DEFAULT_MODEL_ROLES.roles.items()
    }
    roles[AgentRole.RISK_ANALYST] = ModelRoleSettings(
        model="claude-opus-5-5", effort="max", allowed_tools=("get_facts",)
    )
    return ModelRoles(roles=roles)


def test_record_mode_journals_the_tool_calls_of_the_sdk_adapter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registered = _spy_tools(monkeypatch)
    port = build_llm_port("record", tmp_path, roles=_risk_roles(), tools=(get_facts,))
    assert isinstance(port, RecordingLLM)
    assert isinstance(port.inner, ClaudeSdkLLM)
    port.inner.build_options(REQUEST)
    [registered_tool] = registered

    async def call_inside_a_recorded_call() -> list[RecordedToolCall]:
        with tool_journal() as calls:
            await registered_tool.handler({"id": 1})
        return calls

    assert asyncio.run(call_inside_a_recorded_call()) == [
        RecordedToolCall("get_facts", {"id": 1}, is_error=False)
    ]


def test_replay_mode_runs_recorded_tool_calls_on_the_tools(tmp_path: Path) -> None:
    ran: list[dict[str, Any]] = []

    @tool("get_facts", "Return facts.", {})
    async def counting(args: dict[str, Any]) -> dict[str, Any]:
        ran.append(args)
        return {"content": []}

    CallRecordStore(tmp_path).save(
        REQUEST, Answer(text="x"), [RecordedToolCall("get_facts", {"id": 1})]
    )
    port = build_llm_port("replay", tmp_path, tools=(counting,))
    assert asyncio.run(port.call(REQUEST)) == Answer(text="x")
    assert ran == [{"id": 1}]


def test_record_mode_reuses_earlier_recordings_and_fills_the_cache(tmp_path: Path) -> None:
    committed = tmp_path / "committed"
    CallRecordStore(committed).save(REQUEST, Answer(text="recorded"))
    port = build_llm_port(
        "record", tmp_path / "staging", reuse_dirs=(committed,), cache_dir=tmp_path / "cache"
    )
    # The SDK adapter is never called: the model-call guard would fail the test.
    assert asyncio.run(port.call(REQUEST)) == Answer(text="recorded")
    assert CallRecordStore(tmp_path / "staging").holds(REQUEST)
    assert CallRecordStore(tmp_path / "cache").holds(REQUEST)


class _HookClock:
    def now(self) -> datetime:
        return datetime(2030, 1, 1, tzinfo=UTC)


class _UnreadClock:
    def now(self) -> datetime:
        raise AssertionError("the run's own clock must not be read by a hook")


def test_the_guarded_ports_hooks_can_read_their_own_clock(
    tmp_path: Path, config: ProgramConfig
) -> None:
    state = SqliteState(tmp_path / "runs")
    tracer = RunTracer(InMemoryTraceSink(), Redactor.from_name_pools())
    context = _context(tmp_path, tracer)
    port = build_guarded_llm(
        context,
        config=config,
        state=state,
        clock=_UnreadClock(),
        hook_clock=_HookClock(),
        mode="record",
        recordings_dir=tmp_path / "recordings",
    )
    assert isinstance(port, RecordingLLM)
    assert isinstance(port.inner, ClaudeSdkLLM)
    hooks = port.inner.build_options(REQUEST).hooks
    assert hooks is not None
    [matcher] = hooks["PreToolUse"]
    [callback] = matcher.hooks
    hook_input: Any = {
        "session_id": "s1",
        "transcript_path": "",
        "cwd": "",
        "hook_event_name": "PreToolUse",
        "tool_name": "Bash",
        "tool_input": {"command": "ls"},
        "tool_use_id": "tu-1",
    }

    async def decide() -> None:
        await callback(hook_input, "tu-1", {"signal": None})

    asyncio.run(decide())
    [entry] = state.error_log("PRG-ERP", context.run_id)
    assert entry.recorded_at == datetime(2030, 1, 1, tzinfo=UTC)
