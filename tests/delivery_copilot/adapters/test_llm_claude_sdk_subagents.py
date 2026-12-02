"""The SDK adapter defines a role's subagents as ``AgentDefinition``s (Story 6.2, AD-15)."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    AgentDefinition,
    McpSdkServerConfig,
    SdkMcpTool,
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
    SubagentSettings,
)
from delivery_copilot.adapters import llm_claude_sdk
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.ports.llm import LLMConfigError, LLMRequest, Subagent


class Answer(BaseModel):
    """A test output schema."""

    text: str


# Any: SDK tool handlers take and return untyped JSON-like dicts.
@tool("rank_skus", "Rank SKUs.", {})
async def rank_skus(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": []}


@tool("find_utterances", "Find utterances.", {})
async def find_utterances(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": []}


@tool("find_work_items", "Find Work Items.", {})
async def find_work_items(args: dict[str, Any]) -> dict[str, Any]:
    return {"content": []}


TOOLBOX = (rank_skus, find_utterances, find_work_items)
ORCHESTRATOR = AgentRole.FOLLOWUP_ORCHESTRATOR
READER = Subagent("transcript-reader", "Reads the week's utterances.", "You read utterances.")
ITEMS = Subagent("work-item-reader", "Reads the week's Work Items.", "You read Work Items.")


def _roles(**subagents: SubagentSettings) -> ModelRoles:
    roles = {
        role: settings.model_copy(update={"allowed_tools": (), "skills": (), "subagents": {}})
        for role, settings in DEFAULT_MODEL_ROLES.roles.items()
    }
    roles[ORCHESTRATOR] = ModelRoleSettings(
        model="claude-opus-5-5",
        effort="high",
        allowed_tools=("rank_skus",),
        max_turns=20,
        subagents=subagents
        or {
            "transcript-reader": SubagentSettings(
                model="claude-sonnet-5-5",
                effort="medium",
                allowed_tools=("find_utterances",),
                max_turns=7,
            ),
            "work-item-reader": SubagentSettings(
                model="claude-sonnet-5-5", effort="low", allowed_tools=("find_work_items",)
            ),
        },
    )
    return ModelRoles(roles=roles)


@pytest.fixture
def runtime_dir(tmp_path: Path) -> Path:
    plugin = tmp_path / "runtime"
    (plugin / ".claude-plugin").mkdir(parents=True)
    (plugin / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "copilot-agents"}))
    return plugin


def _request(*subagents: Subagent) -> LLMRequest[Answer]:
    return LLMRequest(
        role=ORCHESTRATOR,
        system_prompt="You answer the DM.",
        user_prompt="Which SKUs block UAT?",
        output_schema=Answer,
        subagents=subagents,
    )


def _adapter(runtime_dir: Path, roles: ModelRoles | None = None) -> ClaudeSdkLLM:
    return ClaudeSdkLLM(roles or _roles(), runtime_dir, tools=TOOLBOX)


def test_each_requested_subagent_becomes_an_agent_definition_from_config(
    runtime_dir: Path,
) -> None:
    options = _adapter(runtime_dir).build_options(_request(READER, ITEMS))
    assert options.agents == {
        "transcript-reader": AgentDefinition(
            description="Reads the week's utterances.",
            prompt="You read utterances.",
            tools=["mcp__copilot__find_utterances"],
            model="claude-sonnet-5-5",
            effort="medium",
            maxTurns=7,
            background=False,
            skills=[],
        ),
        "work-item-reader": AgentDefinition(
            description="Reads the week's Work Items.",
            prompt="You read Work Items.",
            tools=["mcp__copilot__find_work_items"],
            model="claude-sonnet-5-5",
            effort="low",
            maxTurns=12,
            background=False,
            skills=[],
        ),
    }


def test_the_orchestrator_gets_only_the_agent_tool_and_every_allowed_tool(
    runtime_dir: Path,
) -> None:
    options = _adapter(runtime_dir).build_options(_request(READER, ITEMS))
    assert options.tools == ["Agent"]
    assert options.allowed_tools == [
        "mcp__copilot__rank_skus",
        "mcp__copilot__find_utterances",
        "mcp__copilot__find_work_items",
        "Agent",
    ]
    assert options.setting_sources == []
    assert options.model == "claude-opus-5-5"
    assert options.max_turns == 20


def test_the_copilot_server_holds_the_roles_and_its_subagents_tools(
    runtime_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    built: list[list[str]] = []

    def spy(
        name: str, version: str = "1.0.0", tools: list[SdkMcpTool[Any]] | None = None
    ) -> McpSdkServerConfig:
        built.append([t.name for t in tools or []])
        return create_sdk_mcp_server(name, version, tools)

    monkeypatch.setattr(llm_claude_sdk, "create_sdk_mcp_server", spy)
    _adapter(runtime_dir).build_options(_request(READER))
    assert built == [["rank_skus", "find_utterances"]]


def test_a_request_without_subagents_gets_no_agents_and_no_agent_tool(runtime_dir: Path) -> None:
    options = _adapter(runtime_dir).build_options(_request())
    assert options.agents is None
    assert options.tools == []
    assert options.allowed_tools == ["mcp__copilot__rank_skus"]


def test_a_requested_subagent_the_role_does_not_configure_is_a_config_error(
    runtime_dir: Path,
) -> None:
    stranger = Subagent("general-purpose", "Does anything.", "You do anything.")
    with pytest.raises(LLMConfigError, match=r"followup_orchestrator.*general-purpose"):
        _adapter(runtime_dir).build_options(_request(READER, stranger))


def test_a_subagent_tool_missing_from_the_toolbox_fails_at_construction(
    runtime_dir: Path,
) -> None:
    roles = _roles(
        reader=SubagentSettings(
            model="claude-sonnet-5-5", effort="low", allowed_tools=("read_files",)
        )
    )
    with pytest.raises(LLMConfigError, match=r"followup_orchestrator.*reader.*read_files"):
        _adapter(runtime_dir, roles)


def test_the_cli_argv_names_the_agents_and_allows_only_the_agent_builtin(
    runtime_dir: Path,
) -> None:
    options = _adapter(runtime_dir).build_options(_request(READER))
    with_cli = dataclasses.replace(options, cli_path="/nonexistent/claude")
    argv = SubprocessCLITransport("prompt", with_cli)._build_command()
    assert argv[argv.index("--tools") + 1] == "Agent"
    assert "--setting-sources=" in argv
