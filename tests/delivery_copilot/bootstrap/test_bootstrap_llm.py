"""Bootstrap wires LLMPort for live, record and replay runs (AD-14, FR-67)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import tool
from pydantic import BaseModel

from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
)
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.llm_recording import RecordingLLM, ReplayLLM
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.bootstrap.llm import LLMMode, build_llm_port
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
    roles = dict(DEFAULT_MODEL_ROLES.roles)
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
