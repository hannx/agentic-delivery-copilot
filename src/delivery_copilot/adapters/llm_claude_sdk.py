"""LLMPort over the Claude Agent SDK, with a locked-down runtime per call (AD-9, AD-15).

Every call gets an explicit system prompt, no user or project settings, no built-in
tools, only the role's in-process tools and Skills, the role's model and effort,
adaptive thinking and a JSON-schema output format. Skills come only from the local
product plugin in the runtime directory.

With a tracer, every call is recorded as an ``agent_call`` event (with the SDK's token
usage and cost) and every tool run as a ``tool_call`` event. The CLI child process keeps
no session transcript, sends no telemetry or error reports, and sees no non-Anthropic
secrets.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import time
from collections.abc import AsyncIterator, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol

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
from delivery_copilot.domain.redaction import JsonLike
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage
from delivery_copilot.ports.llm import LLMCallError, LLMConfigError, LLMRequest
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

MCP_SERVER_NAME = "copilot"
"""Name of the in-process MCP server holding a role's tools."""

PLUGIN_MANIFEST = Path(".claude-plugin") / "plugin.json"

CHILD_ENV: Final[dict[str, str]] = {
    "DISABLE_TELEMETRY": "1",
    "DISABLE_ERROR_REPORTING": "1",
    "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    "LANGFUSE_PUBLIC_KEY": "",
    "LANGFUSE_SECRET_KEY": "",
    "LANGFUSE_HOST": "",
    "MISTRAL_API_KEY": "",
    "SLACK_BOT_TOKEN": "",
    "SLACK_APP_TOKEN": "",
}
"""Overrides for the CLI child process: no telemetry or error reporting, and every
non-Anthropic secret blanked (the child inherits the parent environment otherwise)."""

MS_PER_SECOND: Final = 1000

# Any: SDK tool handlers take and return untyped JSON-like dicts.
type ToolHandler = Any


def _traced_handler(sdk_tool: SdkMcpTool[Any], tracer: TracePort) -> ToolHandler:
    """Return ``sdk_tool``'s handler wrapped to record a ``tool_call`` event."""
    handler = sdk_tool.handler

    # Any: SDK tool handlers take and return untyped JSON-like dicts.
    async def traced(args: Any) -> dict[str, Any]:
        started = time.perf_counter()
        output: JsonLike = None
        error: str | None = None
        is_error = False
        try:
            result = await handler(args)
        except BaseException as exc:  # cancellation too; re-raised unchanged
            is_error = True
            error = f"{type(exc).__name__}: {exc}"
            raise
        else:
            output = result
            is_error = bool(result.get("is_error", False))
            return result
        finally:
            tracer.record(
                TraceEvent(
                    kind=TraceKind.TOOL_CALL,
                    name=sdk_tool.name,
                    input=args,
                    output=output,
                    metadata={
                        "duration_ms": round((time.perf_counter() - started) * MS_PER_SECOND)
                    },
                    is_error=is_error,
                    error=error,
                )
            )

    return traced


def traced_tools(tools: Sequence[SdkMcpTool[Any]], tracer: TracePort) -> list[SdkMcpTool[Any]]:
    """Return copies of ``tools`` whose handlers record a ``tool_call`` event per run.

    A handler exception is recorded as an error event and re-raised.
    """
    return [
        dataclasses.replace(sdk_tool, handler=_traced_handler(sdk_tool, tracer))
        for sdk_tool in tools
    ]


def _agent_call_event(
    request: LLMRequest[Any], model: str | None, result: ResultMessage | None, error: str | None
) -> TraceEvent:
    """Build the ``agent_call`` event for one call.

    ``result`` is the last result seen (None if none arrived); ``error`` marks the call
    failed even if the result itself succeeded.
    """
    role = request.role.value
    prompts: JsonLike = {
        "system_prompt": request.system_prompt,
        "user_prompt": request.user_prompt,
    }
    if result is None:
        return TraceEvent(
            kind=TraceKind.AGENT_CALL,
            name=role,
            role=role,
            model=model,
            input=prompts,
            is_error=True,
            error=error,
        )
    failed = error is not None or result.is_error or result.subtype != "success"
    cost = None if result.total_cost_usd is None else Decimal(str(result.total_cost_usd))
    return TraceEvent(
        kind=TraceKind.AGENT_CALL,
        name=role,
        role=role,
        model=model,
        input=prompts,
        output=result.structured_output,
        metadata={
            "subtype": result.subtype,
            "num_turns": result.num_turns,
            "session_id": result.session_id,
            "duration_ms": result.duration_ms,
            "duration_api_ms": result.duration_api_ms,
        },
        usage=Usage.from_mapping(result.usage),
        cost_usd=cost,
        is_error=failed,
        error=error or (result.subtype if failed else None),
    )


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
        tracer: TracePort | None = None,
    ) -> None:
        """Check the configuration and keep it for later calls.

        Args:
            roles: Model, effort, tools and Skills per agent role.
            runtime_dir: The product plugin directory; also the working directory.
            tools: Every in-process tool any role may be granted.
            query: The SDK entry point; replaced by a fake in tests.
            tracer: Where agent and tool calls are traced; None traces nothing.

        Raises:
            LLMConfigError: The runtime directory is not a plugin, two tools share a
                name, or a role names a tool not in ``tools`` or a Skill with no
                ``skills/<name>/SKILL.md`` in the runtime directory.
        """
        self._roles = roles
        self._runtime_dir = runtime_dir
        self._plugin = _plugin_name(runtime_dir)
        self._tracer = tracer
        if tracer is not None:
            tools = traced_tools(tools, tracer)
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
            extra_args={"no-session-persistence": None},
            env=dict(CHILD_ENV),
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
            self._trace(request, options.model, None, "no result")
            raise LLMCallError(f"role {role}: the SDK returned no result")
        if result.is_error or result.subtype != "success":
            self._trace(request, options.model, result, None)
            raise LLMCallError(
                f"role {role}: call failed with subtype {result.subtype}"
                f" (is_error={result.is_error})"
            )
        try:
            output = request.output_schema.model_validate(result.structured_output)
        except ValidationError as error:
            problem = f"structured output does not fit {request.output_schema.__name__}"
            self._trace(request, options.model, result, problem)
            raise LLMCallError(f"role {role}: {problem}") from error
        self._trace(request, options.model, result, None)
        return output

    async def _final_result(
        self, request: LLMRequest[Any], options: ClaudeAgentOptions
    ) -> ResultMessage | None:
        """Consume the message stream and return its last ``ResultMessage``.

        Any exception, cancellation included, is traced with the last result seen (so its
        usage and cost are kept) and re-raised; only ``ClaudeSDKError`` is wrapped.
        """
        result: ResultMessage | None = None
        try:
            async for message in self._query(prompt=request.user_prompt, options=options):
                if isinstance(message, ResultMessage):
                    result = message
        except BaseException as error:
            self._trace(request, options.model, result, type(error).__name__)
            if isinstance(error, ClaudeSDKError):
                raise LLMCallError(f"role {request.role.value}: SDK call failed") from error
            raise
        return result

    def _trace(
        self,
        request: LLMRequest[Any],
        model: str | None,
        result: ResultMessage | None,
        error: str | None,
    ) -> None:
        """Record the call's ``agent_call`` event, if tracing is on."""
        if self._tracer is not None:
            self._tracer.record(_agent_call_event(request, model, result, error))
