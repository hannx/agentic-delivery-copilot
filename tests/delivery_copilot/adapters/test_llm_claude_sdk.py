"""The Claude Agent SDK adapter locks every call down (AD-9, AD-15)."""

from __future__ import annotations

import asyncio
import dataclasses
import json
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    AssistantMessage,
    ClaudeAgentOptions,
    ClaudeSDKError,
    McpSdkServerConfig,
    Message,
    ResultMessage,
    SdkMcpTool,
    TextBlock,
    create_sdk_mcp_server,
    tool,
)
from claude_agent_sdk._internal.transport.subprocess_cli import SubprocessCLITransport
from pydantic import BaseModel

from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
)
from delivery_copilot.adapters import llm_claude_sdk
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.ports.llm import LLMCallError, LLMConfigError, LLMRequest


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


@tool("send_email", "Never granted to any role.", {})
async def send_email(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": []}


TOOLBOX = (get_facts, list_work_items, send_email)


def _roles() -> ModelRoles:
    roles = dict(DEFAULT_MODEL_ROLES.roles)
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
