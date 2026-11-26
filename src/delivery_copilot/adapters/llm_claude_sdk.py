"""LLMPort over the Claude Agent SDK, with a locked-down runtime per call (AD-9, AD-15).

Every call gets an explicit system prompt, no user or project settings, no built-in
tools, only the role's in-process tools and Skills, the role's model and effort,
adaptive thinking and a JSON-schema output format. Skills come only from the local
product plugin in the runtime directory.
"""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator, Sequence
from pathlib import Path
from typing import Any, Protocol

from claude_agent_sdk import (
    ClaudeAgentOptions,
    ClaudeSDKError,
    Message,
    ResultMessage,
    SdkMcpTool,
    create_sdk_mcp_server,
    query,
)
from pydantic import BaseModel, ValidationError

from delivery_contracts.model_roles import ModelRoles
from delivery_copilot.ports.llm import LLMCallError, LLMConfigError, LLMRequest

logger = logging.getLogger(__name__)

MCP_SERVER_NAME = "copilot"
"""Name of the in-process MCP server holding a role's tools."""

PLUGIN_MANIFEST = Path(".claude-plugin") / "plugin.json"


class QueryFn(Protocol):
    """The shape of ``claude_agent_sdk.query`` that the adapter uses."""

    def __call__(self, *, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        """Start one call and stream its messages."""
        ...


def _plugin_name(runtime_dir: Path) -> str:
    """Read the product plugin's name from its manifest in ``runtime_dir``."""
    manifest = runtime_dir / PLUGIN_MANIFEST
    try:
        name = json.loads(manifest.read_text(encoding="utf-8"))["name"]
    except (OSError, ValueError, KeyError, TypeError) as error:
        raise LLMConfigError(f"no product plugin manifest at {manifest}") from error
    if not isinstance(name, str) or not name:
        raise LLMConfigError(f"product plugin manifest at {manifest} has no name")
    return name


class ClaudeSdkLLM:
    """Calls Claude through the Agent SDK, one locked-down ``query()`` per request."""

    def __init__(
        self,
        roles: ModelRoles,
        runtime_dir: Path,
        tools: Sequence[SdkMcpTool[Any]] = (),
        query: QueryFn = query,
    ) -> None:
        """Check the configuration and keep it for later calls.

        Args:
            roles: Model, effort, tools and Skills per agent role.
            runtime_dir: The product plugin directory; also the working directory.
            tools: Every in-process tool any role may be granted.
            query: The SDK entry point; replaced by a fake in tests.

        Raises:
            LLMConfigError: The runtime directory is not a plugin, two tools share a
                name, or a role names a tool not in ``tools`` or a Skill with no
                ``skills/<name>/SKILL.md`` in the runtime directory.
        """
        self._roles = roles
        self._runtime_dir = runtime_dir
        self._plugin = _plugin_name(runtime_dir)
        self._toolbox: dict[str, SdkMcpTool[Any]] = {}
        for sdk_tool in tools:
            if sdk_tool.name in self._toolbox:
                raise LLMConfigError(f"two tools are named {sdk_tool.name}")
            self._toolbox[sdk_tool.name] = sdk_tool
        self._query = query
        for role, settings in roles.roles.items():
            for name in settings.allowed_tools:
                if name not in self._toolbox:
                    raise LLMConfigError(f"role {role.value} allows unknown tool {name}")
            for name in settings.skills:
                if not (runtime_dir / "skills" / name / "SKILL.md").is_file():
                    raise LLMConfigError(f"role {role.value} names Skill {name} with no SKILL.md")

    def build_options(self, request: LLMRequest[Any]) -> ClaudeAgentOptions:
        """Return the SDK options for ``request``; public so tests can inspect them."""
        settings = self._roles.settings(request.role)
        skills = [f"{self._plugin}:{name}" for name in settings.skills]
        role_tools = [self._toolbox[name] for name in settings.allowed_tools]
        return ClaudeAgentOptions(
            system_prompt=request.system_prompt,
            setting_sources=[],
            tools=["Skill"] if skills else [],
            allowed_tools=[
                *(f"mcp__{MCP_SERVER_NAME}__{name}" for name in settings.allowed_tools),
                *(f"Skill({skill})" for skill in skills),
            ],
            mcp_servers={
                MCP_SERVER_NAME: create_sdk_mcp_server(name=MCP_SERVER_NAME, tools=role_tools)
            },
            strict_mcp_config=True,
            model=settings.model,
            effort=settings.effort,
            thinking={"type": "adaptive"},
            output_format={
                "type": "json_schema",
                "schema": request.output_schema.model_json_schema(),
            },
            plugins=[{"type": "local", "path": str(self._runtime_dir)}],
            skills=skills,
            cwd=self._runtime_dir,
        )

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Run ``request`` and return its validated structured output.

        Raises:
            LLMCallError: The SDK failed, returned an error result or no result, or the
                structured output does not fit ``request.output_schema``.
        """
        role = request.role.value
        options = self.build_options(request)
        logger.info("llm call", extra={"role": role, "model": options.model})
        result = await self._final_result(request, options)
        if result is None:
            raise LLMCallError(f"role {role}: the SDK returned no result")
        if result.is_error or result.subtype != "success":
            raise LLMCallError(
                f"role {role}: call failed with subtype {result.subtype}"
                f" (is_error={result.is_error})"
            )
        try:
            return request.output_schema.model_validate(result.structured_output)
        except ValidationError as error:
            raise LLMCallError(
                f"role {role}: structured output does not fit {request.output_schema.__name__}"
            ) from error

    async def _final_result(
        self, request: LLMRequest[Any], options: ClaudeAgentOptions
    ) -> ResultMessage | None:
        """Consume the message stream and return its last ``ResultMessage``."""
        result: ResultMessage | None = None
        try:
            async for message in self._query(prompt=request.user_prompt, options=options):
                if isinstance(message, ResultMessage):
                    result = message
        except ClaudeSDKError as error:
            raise LLMCallError(f"role {request.role.value}: SDK call failed") from error
        return result
