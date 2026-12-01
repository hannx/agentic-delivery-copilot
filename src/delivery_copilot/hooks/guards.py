"""PreToolUse guard hook of one run: allow-list, turn backstop and write guard (AD-7).

:class:`AgentGuards` is built per run and gives the SDK adapter one PreToolUse hook per
role. Every tool call is checked by the domain guards; a failed check is denied, written
to the Error Log once and traced as a ``hook_decision`` event. Entries and traces hold the
tool name, role and argument key path, never argument values. The hook never raises: if it
cannot check a call, it denies it (fail closed) and logs why.
"""

from __future__ import annotations

import dataclasses
import logging
from collections.abc import Iterator, Mapping
from pathlib import Path, PurePosixPath
from typing import Final

from claude_agent_sdk import (
    HookContext,
    HookInput,
    HookJSONOutput,
    HookMatcher,
    PreToolUseHookSpecificOutput,
)
from claude_agent_sdk.types import HookEvent

from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole, ModelRoles
from delivery_copilot.domain.checks import CheckResult, error_log_entry
from delivery_copilot.domain.guards import (
    TOOL_ALLOW_LIST,
    TURN_LIMIT,
    check_tool_allowed,
    check_tool_paths,
    check_turns,
    mcp_tool_name,
    safe_tool_name,
)
from delivery_copilot.domain.tracing import TraceEvent, TraceKind
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.state import ErrorLogPort
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

PRE_TOOL_USE: Final = "PreToolUse"
SKILL_TOOL: Final = "Skill"
STRUCTURED_OUTPUT_TOOL: Final = "StructuredOutput"
"""The CLI's own tool that returns the call's structured answer; always allowed, unchecked."""
GUARD_HOOK: Final = "guard_hook"
HOOK_FAILED_REASON: Final = "the guard hook could not check this call, so it is denied"


class MalformedHookInputError(ValueError):
    """The SDK handed the hook a tool call without the expected fields."""


def _deny(reason: str) -> HookJSONOutput:
    specific: PreToolUseHookSpecificOutput = {
        "hookEventName": PRE_TOOL_USE,
        "permissionDecision": "deny",
        "permissionDecisionReason": reason,
    }
    return {"hookSpecificOutput": specific}


def _tool_call(hook_input: Mapping[str, object]) -> tuple[str, str, Mapping[str, object]]:
    """Return session ID, tool name and arguments of a PreToolUse input, validated."""
    session = hook_input.get("session_id")
    tool_name = hook_input.get("tool_name")
    tool_input = hook_input.get("tool_input")
    if not isinstance(session, str) or not isinstance(tool_name, str):
        raise MalformedHookInputError("session_id and tool_name must be strings")
    if not isinstance(tool_input, Mapping):
        raise MalformedHookInputError("tool_input must be a mapping")
    return session, tool_name, tool_input


class AgentGuards:
    """The guard hooks of one run's agent calls."""

    def __init__(  # noqa: PLR0913  # the run's identity and every port the hook uses
        self,
        *,
        program_id: str,
        run_id: str,
        run_folder: Path,
        roles: ModelRoles,
        error_log: ErrorLogPort,
        tracer: TracePort,
        clock: Clock,
    ) -> None:
        """Guard the calls of run ``run_id``, whose files belong in ``run_folder``."""
        self._program_id = program_id
        self._run_id = run_id
        self._run_folder = PurePosixPath(run_folder.as_posix())
        self._roles = roles
        self._error_log = error_log
        self._tracer = tracer
        self._clock = clock
        self._tool_calls: dict[str, int] = {}
        self._turn_limit_logged: set[str] = set()

    def allowed_tools(self, role: AgentRole) -> frozenset[str]:
        """Return the SDK tool names ``role`` may call: its tools, and Skill if it has Skills."""
        settings = self._roles.settings(role)
        names = {mcp_tool_name(tool) for tool in settings.allowed_tools}
        if settings.skills:
            names.add(SKILL_TOOL)
        return frozenset(names)

    def for_role(self, role: AgentRole) -> dict[HookEvent, list[HookMatcher]]:
        """Return the SDK hooks of ``role``: one PreToolUse matcher for every tool."""

        async def pre_tool_use(
            hook_input: HookInput, tool_use_id: str | None, context: HookContext
        ) -> HookJSONOutput:
            return self.decide(role, hook_input)

        return {PRE_TOOL_USE: [HookMatcher(hooks=[pre_tool_use])]}

    def decide(self, role: AgentRole, hook_input: Mapping[str, object]) -> HookJSONOutput:
        """Return the hook's answer to one tool call: ``{}`` to allow, or a denial.

        Never raises: a call that cannot be checked is denied and the failure is logged.
        """
        try:
            session, tool_name, tool_input = _tool_call(hook_input)
            if tool_name == STRUCTURED_OUTPUT_TOOL:
                self._trace(role, tool_name, "allow", "")
                return {}
            count = self._tool_calls.get(session, 0) + 1
            self._tool_calls[session] = count
            for result in self._checks(role, tool_name, tool_input, count):
                if not result.passed:
                    return self._refuse(role, tool_name, session, result)
            self._trace(role, tool_name, "allow", "")
        except Exception as error:  # the hook must never raise: fail closed
            # Error type only, no traceback: the message could echo tool arguments.
            logger.error("guard hook failed: %s", type(error).__name__)
            self._trace(role, None, "deny", GUARD_HOOK)
            return _deny(HOOK_FAILED_REASON)
        return {}

    def _checks(
        self, role: AgentRole, tool_name: str, tool_input: Mapping[str, object], count: int
    ) -> Iterator[CheckResult]:
        """Run the guard checks in order, lazily, so the first failure stops the rest."""
        yield check_tool_allowed(tool_name, self.allowed_tools(role), role=role.value)
        yield check_turns(count, self._roles.settings(role).max_turns)
        yield check_tool_paths(tool_input, self._run_folder)

    def _refuse(
        self, role: AgentRole, tool_name: str, session: str, result: CheckResult
    ) -> HookJSONOutput:
        """Deny the call; write one entry, but only one turn-limit entry per session."""
        if result.check != TOOL_ALLOW_LIST:
            result = dataclasses.replace(
                result, detail=f"{role.value} called {safe_tool_name(tool_name)}: {result.detail}"
            )
        if result.check == TURN_LIMIT:
            if session in self._turn_limit_logged:
                self._trace(
                    role, tool_name, "deny", result.check, ErrorType.TURN_LIMIT_REACHED.value
                )
                return _deny(result.detail)
            self._turn_limit_logged.add(session)
        try:
            self._error_log.record_error(
                error_log_entry(
                    result,
                    program_id=self._program_id,
                    run_id=self._run_id,
                    recorded_at=self._clock.now(),
                )
            )
        except Exception as error:  # a lost entry must not let the call through
            # Error type only, no traceback: the message could hold a local path.
            logger.error("guard hook could not write the Error Log: %s", type(error).__name__)
        error_type = None if result.error_type is None else result.error_type.value
        self._trace(role, tool_name, "deny", result.check, error_type)
        return _deny(result.detail)

    def _trace(
        self,
        role: AgentRole,
        tool_name: str | None,
        decision: str,
        check: str,
        error_type: str | None = None,
    ) -> None:
        self._tracer.record(
            TraceEvent(
                kind=TraceKind.HOOK_DECISION,
                name=PRE_TOOL_USE,
                role=role.value,
                input={"tool_name": None if tool_name is None else safe_tool_name(tool_name)},
                metadata={"decision": decision, "check": check, "error_type": error_type},
            )
        )
