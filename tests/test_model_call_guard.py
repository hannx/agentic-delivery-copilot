"""During pytest no test can reach the real Claude Agent SDK ``query`` (no real model call).

``ClaudeSdkLLM`` takes the SDK's ``query`` as a keyword default; the session guard replaces
that default, so an adapter built without an explicit fake fails the test on its first call.
"""

from __future__ import annotations

import json
from pathlib import Path

import anyio
import pytest
from pydantic import BaseModel

from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, AgentRole, ModelRoles
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.ports.llm import LLMRequest


class Answer(BaseModel):
    """A test output schema."""

    text: str


def _roles() -> ModelRoles:
    roles = {
        role: settings.model_copy(update={"allowed_tools": (), "skills": (), "subagents": {}})
        for role, settings in DEFAULT_MODEL_ROLES.roles.items()
    }
    return ModelRoles(roles=roles)


def test_an_adapter_with_the_default_query_fails_the_test(tmp_path: Path) -> None:
    (tmp_path / ".claude-plugin").mkdir()
    (tmp_path / ".claude-plugin" / "plugin.json").write_text(json.dumps({"name": "copilot"}))
    adapter = ClaudeSdkLLM(_roles(), tmp_path)
    request = LLMRequest(
        role=AgentRole.RISK_ANALYST,
        system_prompt="You answer.",
        user_prompt="Answer.",
        output_schema=Answer,
    )

    async def call() -> Answer:
        return await adapter.call(request)

    with pytest.raises(pytest.fail.Exception, match="real Claude Agent SDK"):
        anyio.run(call)
