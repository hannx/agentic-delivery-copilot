"""The Claude Agent SDK adapter locks every call down (AD-9, AD-15)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections.abc import AsyncIterator, Awaitable, Sequence
from dataclasses import replace
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    McpSdkServerConfig,
    Message,
    ResultError,
    ResultMessage,
    SdkMcpTool,
    TextBlock,
    create_sdk_mcp_server,
    tool,
)
from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport
from claude_agent_sdk.types import HookEvent
from pydantic import BaseModel

from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
)
from delivery_copilot.adapters import llm_claude_sdk
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM, HookFactory, traced_tools
from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer
from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.domain.tracing import TraceKind, Usage
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMCallError,
    LLMConfigError,
    LLMRequest,
    LLMTimeoutError,
    LLMTurnLimitError,
)


class Verdict(BaseModel):
    """A test output schema."""

    supported: bool
    reason: str


# Any: SDK tool handlers take and return untyped JSON-like dicts.
@tool("get_facts", "Return facts.", {"fact_id": str})
async def get_facts(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": str(args)}]}


@tool("list_work_items", "Return Work Items.", {})
async def list_work_items(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": []}


@tool("get_milestones", "Never granted to any role.", {})
async def get_milestones(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": []}


TOOLBOX = (get_facts, list_work_items, get_milestones)


def _roles() -> ModelRoles:
    # The test toolbox holds only fake tools and the test runtime only the fake Skill, so no
    # role keeps a product tool or Skill.
    roles = {
        role: settings.model_copy(update={"allowed_tools": (), "skills": (), "subagents": {}})
        for role, settings in DEFAULT_MODEL_ROLES.roles.items()
    }
    roles[AgentRole.RISK_ANALYST] = ModelRoleSettings(
        model="claude-sonnet-5-5",
        effort="high",
        allowed_tools=("get_facts", "list_work_items"),
        skills=("raid",),
    )
    return ModelRoles(roles=roles)


@pytest.fixture
def runtime_dir(tmp_path: Path) -> Path:
    plugin = tmp_path / "runtime"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "copilot-agents"}))
    (plugin / "skills" / "raid").mkdir(parents=True)
    (plugin / "skills" / "raid" / "SKILL.md").write_text("---\nname: raid\n---\n")
    return plugin


def _request(role: AgentRole = AgentRole.RISK_ANALYST) -> LLMRequest[Verdict]:
    return LLMRequest(
        role=role,
        system_prompt="You verify Claims.",
        user_prompt="Is the Claim supported?",
        output_schema=Verdict,
    )


def _result(**overrides: Any) -> ResultMessage:
    values: dict[str, Any] = {
        "subtype": "success",
        "duration_ms": 1,
        "duration_api_ms": 1,
        "is_error": False,
        "num_turns": 1,
        "session_id": "session",
        "structured_output": {"supported": True, "reason": "quoted"},
    }
    values.update(overrides)
    return ResultMessage(**values)


class FakeQuery:
    """Stands in for ``claude_agent_sdk.query`` and yields scripted messages."""

    def __init__(self, messages: Sequence[Message]) -> None:
        """Script the messages every call yields."""
        self.messages = messages
        self.calls: list[tuple[str, ClaudeAgentOptions]] = []

    async def _stream(self) -> AsyncIterator[Message]:
        for message in self.messages:
            yield message

    def __call__(self, *, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        """Record the call and stream the scripted messages."""
        self.calls.append((prompt, options))
        return self._stream()


def _adapter(
    runtime_dir: Path,
    messages: Sequence[Message] = (),
    tools: Sequence[SdkMcpTool[Any]] = TOOLBOX,
) -> tuple[ClaudeSdkLLM, FakeQuery]:
    query = FakeQuery(messages)
    return ClaudeSdkLLM(_roles(), runtime_dir, tools=tools, query=query), query


# --- options: every AD-15 setting, for every role ---


@pytest.mark.parametrize("role", list(AgentRole))
def test_every_role_gets_the_locked_down_baseline(role: AgentRole, runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir)
    settings = _roles().settings(role)
    options = adapter.build_options(_request(role))

    assert options.system_prompt == "You verify Claims."
    assert options.setting_sources == []
    assert options.strict_mcp_config is True
    assert options.model == settings.model
    assert options.effort == settings.effort
    assert options.thinking == {"type": "adaptive"}
    assert options.output_format == {"type": "json_schema", "schema": Verdict.model_json_schema()}
    assert options.plugins == [{"type": "local", "path": str(runtime_dir)}]
    assert Path(str(options.cwd)) == runtime_dir
    assert isinstance(options.mcp_servers, dict)
    assert set(options.mcp_servers) == {"copilot"}
    skills = [f"copilot-agents:{name}" for name in settings.skills]
    assert options.tools == (["Skill"] if settings.skills else [])
    assert options.allowed_tools == [
        *(f"mcp__copilot__{name}" for name in settings.allowed_tools),
        *(f"Skill({skill})" for skill in skills),
    ]
    assert options.skills == skills


def test_role_without_tools_or_skills_gets_nothing(runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir)
    options = adapter.build_options(_request(AgentRole.SUPPORT_VERIFIER))
    assert options.tools == []
    assert options.allowed_tools == []
    assert options.skills == []


def test_role_gets_exactly_its_tools_and_skills(runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir)
    options = adapter.build_options(_request())
    assert options.tools == ["Skill"]
    assert options.allowed_tools == [
        "mcp__copilot__get_facts",
        "mcp__copilot__list_work_items",
        "Skill(copilot-agents:raid)",
    ]
    assert options.skills == ["copilot-agents:raid"]


def test_copilot_server_holds_only_the_roles_tools(
    runtime_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built: list[tuple[str, list[str]]] = []

    def spy(
        name: str, version: str = "1.0.0", tools: list[SdkMcpTool[Any]] | None = None
    ) -> McpSdkServerConfig:
        built.append((name, [t.name for t in tools or []]))
        return create_sdk_mcp_server(name, version, tools)

    monkeypatch.setattr(llm_claude_sdk, "create_sdk_mcp_server", spy)
    adapter, _ = _adapter(runtime_dir)
    adapter.build_options(_request())
    adapter.build_options(_request(AgentRole.SUPPORT_VERIFIER))
    assert built == [("copilot", ["get_facts", "list_work_items"]), ("copilot", [])]


def test_missing_tool_fails_at_construction(runtime_dir: Path) -> None:
    with pytest.raises(LLMConfigError, match=r"risk_analyst.*list_work_items"):
        _adapter(runtime_dir, tools=(get_facts,))


def test_duplicate_tool_name_fails_at_construction(runtime_dir: Path) -> None:
    with pytest.raises(LLMConfigError, match="get_facts"):
        _adapter(runtime_dir, tools=(*TOOLBOX, get_facts))


def test_role_skill_without_skill_file_fails_at_construction(runtime_dir: Path) -> None:
    (runtime_dir / "skills" / "raid" / "SKILL.md").unlink()
    with pytest.raises(LLMConfigError, match=r"risk_analyst.*raid"):
        _adapter(runtime_dir)


def test_runtime_dir_must_be_the_copilot_plugin(tmp_path: Path) -> None:
    with pytest.raises(LLMConfigError, match="plugin"):
        _adapter(tmp_path)


# --- argv built by the SDK's own transport ---


def _argv(options: ClaudeAgentOptions) -> list[str]:
    with_cli = dataclasses.replace(options, cli_path="/nonexistent/claude")
    return SubprocessCLITransport("prompt", with_cli)._build_command()


def _value(argv: list[str], flag: str) -> str:
    return argv[argv.index(flag) + 1]


def test_cli_argv_carries_the_lockdown(runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir)
    argv = _argv(adapter.build_options(_request()))

    assert "--setting-sources=" in argv
    assert not any(a.startswith("--setting-sources=") and a != "--setting-sources=" for a in argv)
    assert _value(argv, "--tools") == "Skill"
    assert _value(argv, "--plugin-dir") == str(runtime_dir)
    assert json.loads(_value(argv, "--json-schema")) == Verdict.model_json_schema()
    assert _value(argv, "--effort") == "high"
    assert _value(argv, "--model") == "claude-sonnet-5-5"
    assert _value(argv, "--system-prompt") == "You verify Claims."
    assert _value(argv, "--thinking") == "adaptive"
    assert "--strict-mcp-config" in argv
    assert _value(argv, "--allowedTools").split(",") == [
        "mcp__copilot__get_facts",
        "mcp__copilot__list_work_items",
        "Skill(copilot-agents:raid)",
    ]


def test_cli_argv_disables_builtins_for_role_without_skills(runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir)
    argv = _argv(adapter.build_options(_request(AgentRole.SUPPORT_VERIFIER)))
    assert _value(argv, "--tools") == ""
    assert "--allowedTools" not in argv
    assert "--setting-sources=" in argv


# --- result handling ---


def test_success_returns_validated_model(runtime_dir: Path) -> None:
    assistant = AssistantMessage(content=[TextBlock(text="thinking aloud")], model="m")
    adapter, query = _adapter(runtime_dir, [assistant, _result()])
    verdict = asyncio.run(adapter.call(_request()))
    assert verdict == Verdict(supported=True, reason="quoted")
    assert [prompt for prompt, _ in query.calls] == ["Is the Claim supported?"]


LOCKDOWN_FIELDS = (
    "system_prompt",
    "setting_sources",
    "tools",
    "allowed_tools",
    "strict_mcp_config",
    "model",
    "effort",
    "thinking",
    "output_format",
    "plugins",
    "skills",
    "cwd",
)


def test_call_hands_the_sdk_the_locked_down_options(runtime_dir: Path) -> None:
    adapter, query = _adapter(runtime_dir, [_result()])
    asyncio.run(adapter.call(_request()))
    sent = query.calls[0][1]
    expected = adapter.build_options(_request())
    for field in LOCKDOWN_FIELDS:
        assert getattr(sent, field) == getattr(expected, field), field
    assert isinstance(sent.mcp_servers, dict)
    assert isinstance(expected.mcp_servers, dict)
    assert set(sent.mcp_servers) == set(expected.mcp_servers) == {"copilot"}


@pytest.mark.parametrize(
    ("result", "subtype"),
    [
        (_result(is_error=True), "success"),
        (_result(subtype="error_max_turns", structured_output=None), "error_max_turns"),
    ],
    ids=["is-error", "error-subtype"],
)
def test_error_result_raises_naming_role_and_subtype(
    result: ResultMessage, subtype: str, runtime_dir: Path
) -> None:
    adapter, _ = _adapter(runtime_dir, [result])
    with pytest.raises(LLMCallError, match=rf"risk_analyst.*{subtype}"):
        asyncio.run(adapter.call(_request()))


def test_missing_result_raises(runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir, [])
    with pytest.raises(LLMCallError, match="risk_analyst"):
        asyncio.run(adapter.call(_request()))


@pytest.mark.parametrize("output", [{"supported": "maybe"}, None, "text"])
def test_bad_structured_output_raises_naming_role(output: object, runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir, [_result(structured_output=output)])
    with pytest.raises(LLMCallError, match="risk_analyst"):
        asyncio.run(adapter.call(_request()))


def test_sdk_failure_is_wrapped(runtime_dir: Path) -> None:
    class BrokenQuery(FakeQuery):
        async def _stream(self) -> AsyncIterator[Message]:
            raise ClaudeSDKError("cli died")
            yield  # pragma: no cover  # makes this an async generator

    adapter = ClaudeSdkLLM(_roles(), runtime_dir, tools=TOOLBOX, query=BrokenQuery([]))
    with pytest.raises(LLMCallError, match="risk_analyst") as caught:
        asyncio.run(adapter.call(_request()))
    assert isinstance(caught.value.__cause__, ClaudeSDKError)


# --- tracing (Story 3.3) ---


def _traced(
    runtime_dir: Path, messages: Sequence[Message] = ()
) -> tuple[ClaudeSdkLLM, InMemoryTraceSink, RunTracer]:
    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools())
    adapter = ClaudeSdkLLM(
        _roles(), runtime_dir, tools=TOOLBOX, query=FakeQuery(messages), tracer=tracer
    )
    return adapter, sink, tracer


SDK_USAGE = {
    "input_tokens": 120,
    "output_tokens": 30,
    "cache_creation_input_tokens": 7,
    "cache_read_input_tokens": 50,
    "service_tier": "standard",
}


def test_success_records_an_agent_call_with_usage_and_cost(runtime_dir: Path) -> None:
    result = _result(
        usage=SDK_USAGE, total_cost_usd=0.0123, num_turns=3, duration_ms=900, duration_api_ms=700
    )
    adapter, sink, tracer = _traced(runtime_dir, [result])
    asyncio.run(adapter.call(_request()))
    [event] = sink.events
    assert event.kind is TraceKind.AGENT_CALL
    assert event.name == "risk_analyst"
    assert event.role == "risk_analyst"
    assert event.model == "claude-sonnet-5-5"
    assert event.input == {
        "system_prompt": "You verify Claims.",
        "user_prompt": "Is the Claim supported?",
    }
    assert event.output == {"supported": True, "reason": "quoted"}
    assert event.usage == Usage(
        input_tokens=120,
        output_tokens=30,
        cache_creation_input_tokens=7,
        cache_read_input_tokens=50,
    )
    assert event.cost_usd == Decimal("0.0123")
    assert not event.is_error
    assert event.metadata == {
        "subtype": "success",
        "num_turns": 3,
        "session_id": "session",
        "duration_ms": 900,
        "duration_api_ms": 700,
    }
    assert tracer.cost_summary().cost_usd == Decimal("0.0123")


def test_error_result_is_traced_with_usage_and_cost_then_raises(runtime_dir: Path) -> None:
    result = _result(
        subtype="error_max_turns",
        is_error=True,
        structured_output=None,
        usage=SDK_USAGE,
        total_cost_usd=0.5,
    )
    adapter, sink, _ = _traced(runtime_dir, [result])
    with pytest.raises(LLMCallError, match="error_max_turns"):
        asyncio.run(adapter.call(_request()))
    [event] = sink.events
    assert event.is_error
    assert event.error == "error_max_turns"
    assert event.cost_usd == Decimal("0.5")
    assert event.usage is not None
    assert event.usage.input_tokens == 120


def test_result_without_cost_is_traced_without_cost(runtime_dir: Path) -> None:
    adapter, sink, tracer = _traced(runtime_dir, [_result()])
    asyncio.run(adapter.call(_request()))
    assert sink.events[0].cost_usd is None
    assert sink.events[0].usage is None
    assert not tracer.cost_summary().complete


def test_a_call_is_traced_with_its_budget_with_or_without_a_result(runtime_dir: Path) -> None:
    request = replace(_request(), max_budget_usd=Decimal("0.05"))
    answered, with_result, _ = _traced(runtime_dir, [_result()])
    silent, without_result, _ = _traced(runtime_dir)

    asyncio.run(answered.call(request))
    with pytest.raises(LLMCallError):
        asyncio.run(silent.call(request))

    for sink in (with_result, without_result):
        assert [event.budget_usd for event in sink.events] == [Decimal("0.05")]


def test_sdk_raise_is_traced_without_usage_then_raises(runtime_dir: Path) -> None:
    class BrokenQuery(FakeQuery):
        async def _stream(self) -> AsyncIterator[Message]:
            raise ClaudeSDKError("cli died")
            yield  # pragma: no cover  # makes this an async generator

    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools())
    adapter = ClaudeSdkLLM(
        _roles(), runtime_dir, tools=TOOLBOX, query=BrokenQuery([]), tracer=tracer
    )
    with pytest.raises(LLMCallError, match="risk_analyst"):
        asyncio.run(adapter.call(_request()))
    [event] = sink.events
    assert event.kind is TraceKind.AGENT_CALL
    assert event.is_error
    assert event.error == "ClaudeSDKError"
    assert event.usage is None
    assert event.cost_usd is None


def test_missing_result_is_traced_as_error(runtime_dir: Path) -> None:
    adapter, sink, _ = _traced(runtime_dir, [])
    with pytest.raises(LLMCallError):
        asyncio.run(adapter.call(_request()))
    assert sink.events[0].is_error
    assert sink.events[0].error == "no result"


def test_traced_tool_records_args_and_result() -> None:
    sink = InMemoryTraceSink()
    [wrapped] = traced_tools([get_facts], RunTracer(sink, Redactor.from_name_pools()))
    assert wrapped.name == "get_facts"
    assert wrapped.description == get_facts.description
    assert wrapped.input_schema == get_facts.input_schema
    result = _run_tool(wrapped.handler({"fact_id": "Ada"}))
    assert result == {"content": [{"type": "text", "text": "{'fact_id': 'Ada'}"}]}
    [event] = sink.events
    assert event.kind is TraceKind.TOOL_CALL
    assert event.name == "get_facts"
    assert event.input == {"fact_id": "[PERSON]"}
    assert event.output == {"content": [{"type": "text", "text": "{'fact_id': '[PERSON]'}"}]}
    assert not event.is_error
    assert isinstance(event.metadata["duration_ms"], int)


def test_traced_tool_error_result_is_flagged() -> None:
    @tool("failing", "Return an error result.", {})
    async def failing(args: dict[str, Any]) -> dict[str, Any]:
        return {"content": [], "is_error": True}

    sink = InMemoryTraceSink()
    [wrapped] = traced_tools([failing], RunTracer(sink, Redactor.from_name_pools()))
    _run_tool(wrapped.handler({}))
    assert sink.events[0].is_error


def test_traced_tool_exception_is_traced_and_re_raised() -> None:
    @tool("broken", "Raise.", {})
    async def broken(args: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("Ada broke it")

    sink = InMemoryTraceSink()
    [wrapped] = traced_tools([broken], RunTracer(sink, Redactor.from_name_pools()))
    with pytest.raises(RuntimeError, match="Ada"):
        _run_tool(wrapped.handler({"q": 1}))
    [event] = sink.events
    assert event.is_error
    assert event.error == "RuntimeError: [PERSON] broke it"
    assert event.output is None


def test_adapter_with_tracer_registers_traced_tools(
    runtime_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built: list[list[SdkMcpTool[Any]]] = []

    def spy(
        name: str, version: str = "1.0.0", tools: list[SdkMcpTool[Any]] | None = None
    ) -> McpSdkServerConfig:
        built.append(list(tools or []))
        return create_sdk_mcp_server(name, version, tools)

    monkeypatch.setattr(llm_claude_sdk, "create_sdk_mcp_server", spy)
    adapter, sink, _ = _traced(runtime_dir)
    adapter.build_options(_request())
    [registered] = built
    assert [t.name for t in registered] == ["get_facts", "list_work_items"]
    _run_tool(registered[1].handler({}))
    assert [e.name for e in sink.events] == ["list_work_items"]


def test_options_turn_off_session_persistence_telemetry_and_other_secrets(
    runtime_dir: Path,
) -> None:
    adapter, _ = _adapter(runtime_dir)
    options = adapter.build_options(_request())
    assert options.extra_args == {"no-session-persistence": None}
    assert options.env == llm_claude_sdk.CHILD_ENV
    assert options.env["DISABLE_TELEMETRY"] == "1"
    assert options.env["DISABLE_ERROR_REPORTING"] == "1"
    for name in ("LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY", "SLACK_BOT_TOKEN"):
        assert options.env[name] == ""
    assert "ANTHROPIC_API_KEY" not in options.env
    assert "--no-session-persistence" in _argv(options)


# Any: SDK tool handlers return untyped JSON-like dicts.
def _run_tool(awaitable: Awaitable[dict[str, Any]]) -> dict[str, Any]:
    async def wait() -> dict[str, Any]:
        return await awaitable

    return asyncio.run(wait())


# --- review fixes: every way a call can end is traced ---


def test_bad_structured_output_is_traced_as_error_with_cost(runtime_dir: Path) -> None:
    result = _result(structured_output={"supported": "maybe"}, total_cost_usd=0.2, usage=SDK_USAGE)
    adapter, sink, _ = _traced(runtime_dir, [result])
    with pytest.raises(LLMCallError, match="Verdict"):
        asyncio.run(adapter.call(_request()))
    [event] = sink.events
    assert event.is_error
    assert event.error == "structured output does not fit Verdict"
    assert event.cost_usd == Decimal("0.2")
    assert event.usage is not None


class _ScriptedFailure(FakeQuery):
    """Yields the scripted messages, then raises ``error``."""

    def __init__(self, messages: Sequence[Message], error: BaseException) -> None:
        super().__init__(messages)
        self.error = error

    async def _stream(self) -> AsyncIterator[Message]:
        for message in self.messages:
            yield message
        raise self.error


def _failing(
    runtime_dir: Path, messages: Sequence[Message], error: BaseException
) -> tuple[ClaudeSdkLLM, InMemoryTraceSink]:
    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools())
    query = _ScriptedFailure(messages, error)
    return ClaudeSdkLLM(_roles(), runtime_dir, tools=TOOLBOX, query=query, tracer=tracer), sink


def test_sdk_error_after_a_result_keeps_its_usage_and_cost(runtime_dir: Path) -> None:
    result = _result(usage=SDK_USAGE, total_cost_usd=0.3)
    adapter, sink = _failing(runtime_dir, [result], ClaudeSDKError("late"))
    with pytest.raises(LLMCallError, match="risk_analyst"):
        asyncio.run(adapter.call(_request()))
    [event] = sink.events
    assert event.is_error
    assert event.error == "ClaudeSDKError"
    assert event.cost_usd == Decimal("0.3")
    assert event.usage is not None


@pytest.mark.parametrize("error", [RuntimeError("boom"), asyncio.CancelledError()])
def test_other_exceptions_are_traced_and_re_raised_unchanged(
    runtime_dir: Path, error: BaseException
) -> None:
    adapter, sink = _failing(runtime_dir, [], error)
    with pytest.raises(type(error)):
        asyncio.run(adapter.call(_request()))
    [event] = sink.events
    assert event.is_error
    assert event.error == type(error).__name__
    assert event.usage is None


def test_cancelled_tool_run_is_traced_as_error() -> None:
    @tool("slow", "Cancelled mid-run.", {})
    async def slow(args: dict[str, Any]) -> dict[str, Any]:
        raise asyncio.CancelledError

    sink = InMemoryTraceSink()
    [wrapped] = traced_tools([slow], RunTracer(sink, Redactor.from_name_pools()))
    with pytest.raises(asyncio.CancelledError):
        _run_tool(wrapped.handler({}))
    assert sink.events[0].is_error
    assert sink.events[0].error == "CancelledError: "


# --- guards: hooks, turn limit, spend cap, timeout, stop subtypes (Story 3.2) ---


def _hook_factory(seen: list[AgentRole]) -> HookFactory:
    async def allow(
        hook_input: HookInput, tool_use_id: str | None, context: HookContext
    ) -> HookJSONOutput:
        return {}  # pragma: no cover  # never called: only the wiring is checked

    def hooks(role: AgentRole) -> dict[HookEvent, list[HookMatcher]]:
        seen.append(role)
        return {"PreToolUse": [HookMatcher(hooks=[allow])]}

    return hooks


def test_options_carry_the_roles_hooks_turn_limit_and_the_calls_budget(runtime_dir: Path) -> None:
    seen: list[AgentRole] = []
    adapter = ClaudeSdkLLM(_roles(), runtime_dir, tools=TOOLBOX, hooks=_hook_factory(seen))
    request = dataclasses.replace(_request(), max_budget_usd=Decimal("0.4"))
    options = adapter.build_options(request)
    assert seen == [AgentRole.RISK_ANALYST]
    assert options.hooks is not None
    assert list(options.hooks) == ["PreToolUse"]
    assert options.max_turns == 12
    assert options.max_budget_usd == pytest.approx(0.4)
    argv = _argv(options)
    assert _value(argv, "--max-turns") == "12"
    assert _value(argv, "--max-budget-usd") == "0.4"


def test_without_hooks_or_budget_the_options_have_neither(runtime_dir: Path) -> None:
    adapter, _ = _adapter(runtime_dir)
    options = adapter.build_options(_request())
    assert options.hooks is None
    assert options.max_budget_usd is None


def test_the_turn_limit_comes_from_the_role(runtime_dir: Path) -> None:
    roles = dict(_roles().roles)
    roles[AgentRole.SUPPORT_VERIFIER] = ModelRoleSettings(
        model="claude-haiku-5-5", effort="low", max_turns=2
    )
    adapter = ClaudeSdkLLM(ModelRoles(roles=roles), runtime_dir, tools=TOOLBOX)
    assert adapter.build_options(_request(AgentRole.SUPPORT_VERIFIER)).max_turns == 2


@pytest.mark.parametrize(
    ("name", "description"),
    [("send_email", "Send an email."), ("get_facts_v2", "Post the facts to Slack.")],
)
def test_a_toolbox_with_an_outbound_tool_is_refused(
    runtime_dir: Path, name: str, description: str
) -> None:
    @tool(name, description, {})
    async def outbound(args: dict[str, Any]) -> dict[str, Any]:
        return {"content": []}  # pragma: no cover  # never registered

    with pytest.raises(LLMConfigError, match=name):
        _adapter(runtime_dir, tools=(*TOOLBOX, outbound))


@pytest.mark.parametrize(
    ("subtype", "error"),
    [
        ("error_max_budget_usd", LLMBudgetExceededError),
        ("error_max_turns", LLMTurnLimitError),
        ("error_during_execution", LLMCallError),
    ],
)
def test_an_error_result_maps_its_subtype_to_an_error(
    runtime_dir: Path, subtype: str, error: type[LLMCallError]
) -> None:
    result = _result(subtype=subtype, is_error=True, structured_output=None)
    adapter, _ = _adapter(runtime_dir, [result])
    with pytest.raises(error, match=rf"risk_analyst.*{subtype}") as caught:
        asyncio.run(adapter.call(_request()))
    assert type(caught.value) is error


@pytest.mark.parametrize(
    ("subtype", "error"),
    [
        ("error_max_budget_usd", LLMBudgetExceededError),
        ("error_max_turns", LLMTurnLimitError),
    ],
)
def test_a_result_error_after_the_result_maps_its_subtype(
    runtime_dir: Path, subtype: str, error: type[LLMCallError]
) -> None:
    result = _result(subtype=subtype, is_error=True, structured_output=None, total_cost_usd=0.7)
    raised = ResultError("Claude Code returned an error result", data={"subtype": subtype})
    adapter, sink = _failing(runtime_dir, [result], raised)
    with pytest.raises(error, match="risk_analyst") as caught:
        asyncio.run(adapter.call(_request()))
    assert isinstance(caught.value.__cause__, ResultError)
    [event] = sink.events
    assert event.cost_usd == Decimal("0.7")


def test_a_result_error_without_a_result_maps_its_own_subtype(runtime_dir: Path) -> None:
    raised = ResultError("stopped", data={"subtype": "error_max_turns"})
    adapter, _ = _failing(runtime_dir, [], raised)
    with pytest.raises(LLMTurnLimitError):
        asyncio.run(adapter.call(_request()))


def test_a_sdk_error_after_a_stop_result_maps_the_results_subtype(runtime_dir: Path) -> None:
    result = _result(subtype="error_max_budget_usd", is_error=True, structured_output=None)
    adapter, _ = _failing(runtime_dir, [result], ClaudeSDKError("exit 1"))
    with pytest.raises(LLMBudgetExceededError):
        asyncio.run(adapter.call(_request()))


class _HangingQuery(FakeQuery):
    """Yields the scripted messages, then never ends; records whether it was closed."""

    def __init__(self, messages: Sequence[Message]) -> None:
        super().__init__(messages)
        self.closed = False

    async def _stream(self) -> AsyncIterator[Message]:
        try:
            for message in self.messages:
                yield message
            await asyncio.Event().wait()
        finally:
            self.closed = True


def test_a_call_that_hangs_is_stopped_at_the_timeout_and_traced(runtime_dir: Path) -> None:
    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools())
    result = _result(subtype="success", total_cost_usd=0.1)
    adapter = ClaudeSdkLLM(
        _roles(),
        runtime_dir,
        tools=TOOLBOX,
        query=_HangingQuery([result]),
        tracer=tracer,
        call_timeout_seconds=0.05,
    )
    query = adapter._query
    assert isinstance(query, _HangingQuery)
    with pytest.raises(LLMTimeoutError, match="risk_analyst"):
        asyncio.run(adapter.call(_request()))
    [event] = sink.events
    assert event.is_error
    assert event.error == "timeout"
    assert event.cost_usd == Decimal("0.1")
    assert query.closed


def test_a_stray_timeout_error_from_the_sdk_is_not_the_call_timeout(runtime_dir: Path) -> None:
    adapter, sink = _failing(runtime_dir, [], TimeoutError("socket read timed out"))
    with pytest.raises(TimeoutError) as caught:
        asyncio.run(adapter.call(_request()))
    assert not isinstance(caught.value, LLMTimeoutError)
    [event] = sink.events
    assert event.error == "TimeoutError"


class _UnclosableStream:
    """An async iterator without ``aclose`` that never ends."""

    def __aiter__(self) -> _UnclosableStream:
        return self

    async def __anext__(self) -> Message:
        await asyncio.Event().wait()
        raise StopAsyncIteration  # pragma: no cover  # never reached


def test_a_timed_out_stream_without_aclose_still_times_out(runtime_dir: Path) -> None:
    def query(*, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        return _UnclosableStream()

    adapter = ClaudeSdkLLM(
        _roles(), runtime_dir, tools=TOOLBOX, query=query, call_timeout_seconds=0.05
    )
    with pytest.raises(LLMTimeoutError):
        asyncio.run(adapter.call(_request()))


class _BadCloseStream(_UnclosableStream):
    """A never-ending stream whose ``aclose`` fails."""

    async def aclose(self) -> None:
        raise RuntimeError("close failed")


def test_a_failing_close_after_a_timeout_is_logged_and_the_timeout_raised(
    runtime_dir: Path, caplog: pytest.LogCaptureFixture
) -> None:
    def query(*, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        return _BadCloseStream()

    adapter = ClaudeSdkLLM(
        _roles(), runtime_dir, tools=TOOLBOX, query=query, call_timeout_seconds=0.05
    )
    with pytest.raises(LLMTimeoutError):
        asyncio.run(adapter.call(_request()))
    assert "closing a timed-out SDK stream failed: RuntimeError" in caplog.text
