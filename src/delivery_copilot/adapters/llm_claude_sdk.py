"""LLMPort over the Claude Agent SDK, with a locked-down runtime per call (AD-9, AD-15).

Every call gets an explicit system prompt, no user or project settings, no built-in
tools, only the role's in-process tools and Skills, the role's model and effort,
adaptive thinking and a JSON-schema output format. Skills come only from the local
product plugin in the runtime directory.

Each call also gets the run's guard hooks for its role, the role's turn limit and what is
left of the run's spend cap; a call that runs past its timeout is stopped. A stop for the
budget or the turn limit raises its own error. No tool that could reach people is accepted.

With a tracer, every call is recorded as an ``agent_call`` event (with the SDK's token
usage and cost) and every tool run as a ``tool_call`` event. The CLI child process keeps
no session transcript, sends no telemetry or error reports, and sees no non-Anthropic
secrets.
"""

from __future__ import annotations

import dataclasses
import json
import logging
import re
import time
from collections.abc import AsyncIterator, Callable, Collection, Sequence
from decimal import Decimal
from pathlib import Path
from typing import Any, Final, Protocol

import anyio
from claude_agent_sdk import (
    AgentDefinition,
    ClaudeAgentOptions,
    ClaudeSDKError,
    CLINotFoundError,
    HookMatcher,
    Message,
    ProcessError,
    ResultError,
    ResultMessage,
    SdkMcpTool,
    create_sdk_mcp_server,
    query,
)
from claude_agent_sdk.types import HookEvent
from pydantic import BaseModel, ValidationError

from delivery_contracts.model_roles import AgentRole, ModelRoles, ModelRoleSettings
from delivery_copilot.adapters.output_schema import strict_output_schema
from delivery_copilot.domain.guards import COPILOT_SERVER, check_tool_is_internal, mcp_tool_name
from delivery_copilot.domain.redaction import JsonLike, Redactor
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMCallError,
    LLMConfigError,
    LLMRequest,
    LLMTimeoutError,
    LLMTurnLimitError,
    Subagent,
)
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

MCP_SERVER_NAME = COPILOT_SERVER
"""Name of the in-process MCP server holding a role's tools."""

AGENT_TOOL: Final = "Agent"
"""The one built-in tool a role with subagents gets: it starts a subagent (Story 6.2)."""

HookFactory = Callable[[AgentRole], dict[HookEvent, list[HookMatcher]]]
"""Builds the SDK hooks of one role's calls (the run's guards)."""

STOP_ERRORS: Final[dict[str, type[LLMCallError]]] = {
    "error_max_budget_usd": LLMBudgetExceededError,
    "error_max_turns": LLMTurnLimitError,
}
"""SDK result subtypes that mean the call was stopped by a limit, and their errors."""
TIMEOUT: Final = "timeout"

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
            budget_usd=request.max_budget_usd,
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
        budget_usd=request.max_budget_usd,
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


def _stop_error(
    role: str, subtype: str | None, text: str, detail: str | None = None
) -> LLMCallError:
    """Return the error for a call that ended with ``subtype``: a stop error or a call error.

    ``detail``, the redacted reason, is kept on the error and added to its message.
    """
    error = STOP_ERRORS.get(subtype or "", LLMCallError)
    message = f"role {role}: {text}" if detail is None else f"role {role}: {text}: {detail}"
    return error(message, detail=detail)


_HOME: Final = re.compile(r"(?:/Users|/home)/[^/\s]+")
"""A home folder in a path; it names the local user, so it becomes ``~``."""


def _reason_parts(  # noqa: PLR0913  # every field the CLI may report about a failure
    *,
    subtype: str | None = None,
    api_error_status: int | None = None,
    errors: Sequence[str] | None = None,
    text: str | None = None,
    exit_code: int | None = None,
    stderr: str | None = None,
) -> list[str]:
    parts = [] if subtype is None else [f"subtype {subtype}"]
    if api_error_status is not None:
        parts.append(f"API status {api_error_status}")
    if errors:
        parts.append(f"errors: {'; '.join(errors)}")
    if text:
        parts.append(f"CLI said: {text}")
    if exit_code is not None:
        parts.append(f"exit code {exit_code}")
    if stderr:
        parts.append(f"stderr: {stderr}")
    return parts


def _result_reason(result: ResultMessage) -> list[str]:
    """What an error result says about its failure."""
    return _reason_parts(
        subtype=result.subtype,
        api_error_status=result.api_error_status,
        errors=result.errors,
        text=result.result,
    )


def _sdk_error_reason(error: ClaudeSDKError, result: ResultMessage | None) -> list[str]:
    """What an SDK exception says about its failure, or the last result when it says nothing.

    A missing CLI is named without its path; any other exception gives its type and text.
    """
    if isinstance(error, ResultError):
        return _reason_parts(
            subtype=error.subtype,
            api_error_status=error.api_error_status,
            errors=error.errors,
            text=error.result,
            exit_code=error.exit_code,
        )
    if isinstance(error, ProcessError):
        parts = _reason_parts(exit_code=error.exit_code, stderr=error.stderr)
    elif isinstance(error, CLINotFoundError):
        parts = ["the Claude Code CLI was not found"]
    else:
        parts = [f"{type(error).__name__}: {error}"]
    if result is not None and result.is_error:
        parts = [*_result_reason(result), *parts]
    return parts


def _sdk_error_subtype(error: ClaudeSDKError, result: ResultMessage | None) -> str | None:
    """The subtype of an SDK error: its own if it is a ``ResultError``, else the result's."""
    if isinstance(error, ResultError) and error.subtype:
        return error.subtype
    return None if result is None else result.subtype


async def _close(stream: AsyncIterator[Message]) -> None:
    """Close a timed-out message stream if it can be closed; a failure is only logged."""
    aclose = getattr(stream, "aclose", None)
    if aclose is None:
        return
    try:
        await aclose()
    except Exception as error:  # the call has already failed; report the timeout
        logger.warning("closing a timed-out SDK stream failed: %s", type(error).__name__)


MAX_DETAIL_CHARS: Final = 600
"""A failure reason is cut to this many characters, ellipsis included."""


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


def _check_roles(roles: ModelRoles, toolbox: Collection[str], runtime_dir: Path) -> None:
    """Refuse a role or subagent naming a tool not in ``toolbox`` or a Skill with no file."""
    for role, settings in roles.roles.items():
        for name in settings.allowed_tools:
            if name not in toolbox:
                raise LLMConfigError(f"role {role.value} allows unknown tool {name}")
        for name in settings.skills:
            if not (runtime_dir / "skills" / name / "SKILL.md").is_file():
                raise LLMConfigError(f"role {role.value} names Skill {name} with no SKILL.md")
        for subagent, sub in settings.subagents.items():
            unknown = [name for name in sub.allowed_tools if name not in toolbox]
            if unknown:
                raise LLMConfigError(
                    f"role {role.value} subagent {subagent} allows unknown tool {unknown[0]}"
                )


class ClaudeSdkLLM:
    """Calls Claude through the Agent SDK, one locked-down ``query()`` per request."""

    def __init__(  # noqa: PLR0913  # every setting of the locked-down runtime
        self,
        roles: ModelRoles,
        runtime_dir: Path,
        *,
        tools: Sequence[SdkMcpTool[Any]] = (),
        query: QueryFn = query,
        tracer: TracePort | None = None,
        hooks: HookFactory | None = None,
        call_timeout_seconds: float | None = None,
        redactor: Redactor | None = None,
    ) -> None:
        """Check the configuration and keep it for later calls.

        Args:
            roles: Model, effort, tools and Skills per agent role.
            runtime_dir: The product plugin directory; also the working directory.
            tools: Every in-process tool any role may be granted.
            query: The SDK entry point; replaced by a fake in tests.
            tracer: Where agent and tool calls are traced; None traces nothing.
            hooks: Builds each role's SDK hooks (the run's guards); None adds none.
            call_timeout_seconds: Wall time after which a call is stopped; None waits.
            redactor: Redacts a failure's reason before it leaves the adapter; the name
                pools and credential shapes if None.

        Raises:
            LLMConfigError: The runtime directory is not a plugin, a tool could reach
                people, two tools share a name, or a role names a tool not in ``tools``
                or a Skill with no ``skills/<name>/SKILL.md`` in the runtime directory.
        """
        self._roles = roles
        self._runtime_dir = runtime_dir
        self._plugin = _plugin_name(runtime_dir)
        self._tracer = tracer
        self._hooks = hooks
        self._timeout = call_timeout_seconds
        self._redactor = redactor or Redactor.from_name_pools()
        for sdk_tool in tools:
            internal = check_tool_is_internal(sdk_tool.name, sdk_tool.description)
            if not internal.passed:
                raise LLMConfigError(internal.detail)
        if tracer is not None:
            tools = traced_tools(tools, tracer)
        self._toolbox: dict[str, SdkMcpTool[Any]] = {}
        for sdk_tool in tools:
            if sdk_tool.name in self._toolbox:
                raise LLMConfigError(f"two tools are named {sdk_tool.name}")
            self._toolbox[sdk_tool.name] = sdk_tool
        self._query = query
        _check_roles(roles, self._toolbox, runtime_dir)

    @property
    def call_timeout_seconds(self) -> float | None:
        """Wall time after which a call is stopped; None waits for ever."""
        return self._timeout

    def build_options(self, request: LLMRequest[Any]) -> ClaudeAgentOptions:
        """Return the SDK options for ``request``; public so tests can inspect them.

        Each subagent of the request becomes an ``AgentDefinition``: its description and
        prompt from the request, its model, effort, tools and turn limit from the role's
        config. The role then also gets the ``Agent`` tool, and the copilot server holds its
        subagents' tools as well as its own.

        Raises:
            LLMConfigError: The request names a subagent its role does not configure.
        """
        settings = self._roles.settings(request.role)
        skills = [f"{self._plugin}:{name}" for name in settings.skills]
        agents = self._agents(request, settings)
        names = list(settings.allowed_tools)
        for subagent in request.subagents:
            names += [n for n in settings.subagents[subagent.name].allowed_tools if n not in names]
        builtins = [*(["Skill"] if skills else []), *([AGENT_TOOL] if agents else [])]
        return ClaudeAgentOptions(
            system_prompt=request.system_prompt,
            setting_sources=[],
            tools=builtins,
            allowed_tools=[
                *(mcp_tool_name(name) for name in names),
                *(f"Skill({skill})" for skill in skills),
                *([AGENT_TOOL] if agents else []),
            ],
            mcp_servers={
                MCP_SERVER_NAME: create_sdk_mcp_server(
                    name=MCP_SERVER_NAME, tools=[self._toolbox[name] for name in names]
                )
            },
            agents=agents or None,
            strict_mcp_config=True,
            model=settings.model,
            effort=settings.effort,
            thinking={"type": "adaptive"},
            output_format={
                "type": "json_schema",
                "schema": strict_output_schema(request.output_schema),
            },
            plugins=[{"type": "local", "path": str(self._runtime_dir)}],
            skills=skills,
            cwd=self._runtime_dir,
            extra_args={"no-session-persistence": None},
            env=dict(CHILD_ENV),
            hooks=None if self._hooks is None else self._hooks(request.role),
            max_turns=settings.max_turns,
            max_budget_usd=(
                None if request.max_budget_usd is None else float(request.max_budget_usd)
            ),
        )

    def _agents(
        self, request: LLMRequest[Any], settings: ModelRoleSettings
    ) -> dict[str, AgentDefinition]:
        """The ``AgentDefinition`` of each subagent of ``request``, by name."""
        return {
            subagent.name: self._agent(request, subagent, settings)
            for subagent in request.subagents
        }

    @staticmethod
    def _agent(
        request: LLMRequest[Any], subagent: Subagent, settings: ModelRoleSettings
    ) -> AgentDefinition:
        sub = settings.subagents.get(subagent.name)
        if sub is None:
            raise LLMConfigError(
                f"role {request.role.value} asks for subagent {subagent.name},"
                " which its config does not define"
            )
        return AgentDefinition(
            description=subagent.description,
            prompt=subagent.prompt,
            tools=[mcp_tool_name(name) for name in sub.allowed_tools],
            model=sub.model,
            effort=sub.effort,
            maxTurns=sub.max_turns,
            background=False,
            skills=[],
        )

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Run ``request`` and return its validated structured output.

        Raises:
            LLMBudgetExceededError: The call stopped at its spend cap.
            LLMTurnLimitError: The call stopped at its turn limit.
            LLMTimeoutError: The call did not finish within its timeout.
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
            raise _stop_error(
                role,
                result.subtype,
                f"call failed with subtype {result.subtype} (is_error={result.is_error})",
                self._detail(_result_reason(result)),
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
        usage and cost are kept) and re-raised. A timeout becomes ``LLMTimeoutError``; a
        ``ClaudeSDKError`` becomes the stop error of its subtype, else ``LLMCallError``. After
        a timeout the stream is closed, so the CLI child process ends with the call.
        """
        role = request.role.value
        result: ResultMessage | None = None
        stream = self._query(prompt=request.user_prompt, options=options)
        try:
            with anyio.move_on_after(self._timeout) as scope:
                async for message in stream:
                    if isinstance(message, ResultMessage):
                        result = message
        except BaseException as error:
            self._trace(request, options.model, result, type(error).__name__)
            if isinstance(error, ClaudeSDKError):
                subtype = _sdk_error_subtype(error, result)
                detail = self._detail(_sdk_error_reason(error, result))
                raise _stop_error(role, subtype, "SDK call failed", detail) from error
            raise
        if scope.cancelled_caught:
            await _close(stream)
            self._trace(request, options.model, result, TIMEOUT)
            raise LLMTimeoutError(f"role {role}: call stopped after {self._timeout} seconds")
        return result

    def _detail(self, parts: Sequence[str]) -> str | None:
        """The reason as one redacted line, cut to :data:`MAX_DETAIL_CHARS`; None if empty."""
        if not parts:
            return None
        text = _HOME.sub("~", " ".join("; ".join(parts).split()))
        text = self._redactor.redact(text)
        if len(text) > MAX_DETAIL_CHARS:
            text = f"{text[: MAX_DETAIL_CHARS - 1]}\N{HORIZONTAL ELLIPSIS}"
        return text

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
