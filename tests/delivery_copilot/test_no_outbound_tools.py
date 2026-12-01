"""No agent tool can send email, post to a channel or reach Stakeholders (FR-38, AD-15).

Every registered product tool is checked, and so are the SDK options every role gets from
the committed Program config: built-in tools off, only in-process ``copilot`` tools and
product Skills allowed, and every allowed tool one of the checked product tools.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.agents.runtime_dir import AGENT_PLUGIN_NAME, AGENT_RUNTIME_DIR
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.domain.guards import check_tool_is_internal, mcp_tool_name
from delivery_copilot.ports.llm import LLMRequest


class _Answer(BaseModel):
    """A test output schema."""

    text: str


def test_every_registered_product_tool_is_internal() -> None:
    names = [sdk_tool.name for sdk_tool in PRODUCT_TOOLS]
    assert len(names) == len(set(names))
    for sdk_tool in PRODUCT_TOOLS:  # pragma: no cover  # no product tool until Story 3.5
        result = check_tool_is_internal(sdk_tool.name, sdk_tool.description)
        assert result.passed, result.detail


@pytest.mark.parametrize("role", list(AgentRole))
def test_every_roles_options_reach_only_internal_tools(role: AgentRole, repo_root: Path) -> None:
    config = load_program_config(repo_root / "config" / "programs", "PRG-ERP")
    adapter = ClaudeSdkLLM(config.model_roles, AGENT_RUNTIME_DIR, tools=PRODUCT_TOOLS)
    request = LLMRequest(role=role, system_prompt="s", user_prompt="u", output_schema=_Answer)
    options = adapter.build_options(request)
    settings = config.model_roles.settings(role)
    product = {sdk_tool.name for sdk_tool in PRODUCT_TOOLS}
    assert options.tools == (["Skill"] if settings.skills else [])
    assert options.setting_sources == []
    assert options.strict_mcp_config is True
    assert isinstance(options.mcp_servers, dict)
    assert set(options.mcp_servers) == {"copilot"}
    assert set(settings.allowed_tools) <= product
    assert options.allowed_tools == [
        *(mcp_tool_name(name) for name in settings.allowed_tools),
        *(f"Skill({AGENT_PLUGIN_NAME}:{skill})" for skill in settings.skills),
    ]
