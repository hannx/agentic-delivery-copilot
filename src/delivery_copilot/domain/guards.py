"""Guard checks of agent calls: allow-list, outbound tools, write paths, spend and turns.

Pure functions returning :class:`CheckResult` (AD-7). The PreToolUse hook runs the
allow-list, turn and path checks on every tool call; the SDK adapter refuses any tool that
could reach people; the agent step runner checks the spend cap before each call (FR-38,
FR-44, FR-47). Failure details are written by code and never echo argument values or paths.
"""

from __future__ import annotations

import posixpath
import re
from collections.abc import Collection, Mapping, Sequence
from decimal import ROUND_HALF_UP, Decimal
from pathlib import PurePosixPath
from typing import Final

from delivery_contracts.error_log import ErrorType
from delivery_copilot.domain.checks import CheckResult

COPILOT_SERVER: Final = "copilot"
"""Name of the in-process MCP server that holds a role's tools."""

TOOL_ALLOW_LIST: Final = "tool_allow_list"
SUBAGENT_ALLOW_LIST: Final = "subagent_allow_list"
NO_OUTBOUND_TOOLS: Final = "no_outbound_tools"
WRITE_GUARD: Final = "write_guard"
SPEND_CAP: Final = "spend_cap"
TURN_LIMIT: Final = "turn_limit"

OUTBOUND_WORDS: Final = frozenset(
    {
        "email",
        "mail",
        "send",
        "post",
        "slack",
        "teams",
        "notify",
        "message",
        "stakeholder",
        "webhook",
        "publish",
        "share",
        "invite",
        "reply",
        "forward",
        "sms",
        "chat",
        "dm",
        "tweet",
        "upload",
        "export",
        "notification",
    }
)
"""Words in a tool's name or description that mean it could reach people (FR-38)."""

PROTECTED_SEGMENTS: Final = frozenset({"evals"})
"""Path segments no agent may reach: the eval set and its answer key (AD-3)."""

MONEY_QUANTUM: Final = Decimal("0.0001")
_WORD: Final = re.compile(r"[a-z]+")
_CAMEL_BOUNDARY: Final = re.compile(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
SAFE_TOOL_NAME: Final = re.compile(r"^[A-Za-z0-9_.:()-]{1,100}$")
"""A tool name safe to write into an Error Log detail or a trace."""
UNRECOGNISED_TOOL: Final = "an unrecognised tool"
UNRECOGNISED_SUBAGENT: Final = "an unrecognised subagent"
_PLURAL: Final = "s"
_HOME: Final = "~"


def mcp_tool_name(tool: str) -> str:
    """Return the SDK's name of the in-process tool ``tool``."""
    return f"mcp__{COPILOT_SERVER}__{tool}"


def safe_tool_name(tool_name: str) -> str:
    """Return ``tool_name`` if it is a plain tool name, else a fixed text.

    The name comes from the model, so only a name matching :data:`SAFE_TOOL_NAME` is
    written into details and traces.
    """
    return tool_name if SAFE_TOOL_NAME.fullmatch(tool_name) else UNRECOGNISED_TOOL


def check_tool_allowed(tool_name: str, allowed: Collection[str], *, role: str) -> CheckResult:
    """Pass if ``tool_name`` is on ``role``'s allow-list."""
    if tool_name in allowed:
        return CheckResult.ok(TOOL_ALLOW_LIST)
    return CheckResult.failed(
        TOOL_ALLOW_LIST,
        ErrorType.TOOL_NOT_ALLOWED,
        f"{role} called {safe_tool_name(tool_name)}, which is not on its allow-list",
    )


def check_subagent_allowed(
    subagent_type: object,
    configured: Collection[str],
    *,
    role: str,
    model: object = None,
    background: object = None,
) -> CheckResult:
    """Pass if an ``Agent`` call starts a configured subagent on its model, in the call.

    ``subagent_type``, ``model`` and ``background`` are the call's arguments. A call that names
    a model of its own fails, since a subagent's model comes from the Program config; so does
    one that runs the subagent in the background, past the call's turns and spend. The name
    comes from the model, so the detail names it only if it is a plain tool name.
    """
    shown = UNRECOGNISED_SUBAGENT
    if isinstance(subagent_type, str) and SAFE_TOOL_NAME.fullmatch(subagent_type):
        shown = subagent_type
    if not isinstance(subagent_type, str) or subagent_type not in configured:
        detail = f"{role} asked for subagent {shown}, which is not configured for it"
    elif model is not None:
        detail = (
            f"{role} asked for subagent {shown} on a model of its own; models come from the config"
        )
    elif background:
        detail = (
            f"{role} asked for subagent {shown} in the background; subagents run within the call"
        )
    else:
        return CheckResult.ok(SUBAGENT_ALLOW_LIST)
    return CheckResult.failed(SUBAGENT_ALLOW_LIST, ErrorType.TOOL_NOT_ALLOWED, detail)


def _outbound_words(text: str) -> set[str]:
    words = _WORD.findall(_CAMEL_BOUNDARY.sub(" ", text).lower())
    return {
        word
        for word in words
        if word in OUTBOUND_WORDS or word.removesuffix(_PLURAL) in OUTBOUND_WORDS
    }


def check_tool_is_internal(name: str, description: str) -> CheckResult:
    """Pass unless the tool's name or description says it could send, post or notify."""
    found = _outbound_words(name) | _outbound_words(description)
    if not found:
        return CheckResult.ok(NO_OUTBOUND_TOOLS)
    return CheckResult.failed(
        NO_OUTBOUND_TOOLS,
        ErrorType.TOOL_NOT_ALLOWED,
        f"tool {name} could reach people (words: {', '.join(sorted(found))})",
    )


def _strings(value: object, path: str) -> list[tuple[str, str]]:
    """Every string in ``value`` with its key path, depth first in order."""
    if isinstance(value, str):
        return [(path, value)]
    if isinstance(value, Mapping):
        return [
            item
            for key, inner in value.items()
            for item in _strings(inner, f"{path}.{key}" if path else str(key))
        ]
    if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        return [
            item
            for index, inner in enumerate(value)
            for item in _strings(inner, f"{path}[{index}]")
        ]
    return []


def _path_failure(value: str, root: str, protected: frozenset[str]) -> ErrorType | None:
    text = value.replace("\\", "/")
    if text.startswith(_HOME):
        return ErrorType.WRITE_OUTSIDE_RUN_FOLDER
    resolved = posixpath.normpath(posixpath.join(root, text))
    if resolved != root and not resolved.startswith(root.rstrip("/") + "/"):
        return ErrorType.WRITE_OUTSIDE_RUN_FOLDER
    inside = {segment.lower() for segment in posixpath.relpath(resolved, root).split("/")}
    if {name.lower() for name in protected} & inside:
        return ErrorType.PROTECTED_PATH_ACCESS
    return None


_FAILURE_TEXTS: Final = {
    ErrorType.WRITE_OUTSIDE_RUN_FOLDER: "resolves outside the run folder",
    ErrorType.PROTECTED_PATH_ACCESS: "reaches a protected folder",
}


def check_tool_paths(
    tool_input: Mapping[str, object],
    run_folder: PurePosixPath,
    protected: frozenset[str] = PROTECTED_SEGMENTS,
) -> CheckResult:
    """Pass if every string argument, read as a path, stays in the run folder.

    The check is lexical: each string value (recursively) is joined to ``run_folder`` and
    normalised; it fails if it starts with ``~``, lands outside the folder, or has a
    ``protected`` segment inside it. Product tools take IDs, not paths, so a string like
    ``A/B testing`` resolves inside and passes. The detail names the argument's key path,
    never its value.
    """
    root = posixpath.normpath(str(run_folder))
    for key_path, value in _strings(tool_input, ""):
        failure = _path_failure(value, root, protected)
        if failure is not None:
            return CheckResult.failed(
                WRITE_GUARD, failure, f"argument {key_path} {_FAILURE_TEXTS[failure]}"
            )
    return CheckResult.ok(WRITE_GUARD)


def _usd(amount: Decimal) -> Decimal:
    return amount.quantize(MONEY_QUANTUM, rounding=ROUND_HALF_UP)


def check_spend(spent: Decimal, cap: Decimal, calls_without_cost: int = 0) -> CheckResult:
    """Pass while ``spent`` is below the run's spend ``cap`` (US dollars).

    If any call so far reported no cost, the spend is unknown and the check fails closed.
    """
    if calls_without_cost:
        return CheckResult.failed(
            SPEND_CAP,
            ErrorType.BUDGET_EXHAUSTED,
            f"the spend could not be measured: {calls_without_cost} agent calls reported no cost",
        )
    if spent < cap:
        return CheckResult.ok(SPEND_CAP)
    return CheckResult.failed(
        SPEND_CAP,
        ErrorType.BUDGET_EXHAUSTED,
        f"spent USD {_usd(spent)} of the USD {_usd(cap)} cap",
    )


def check_turns(count: int, limit: int) -> CheckResult:
    """Pass while the ``count``-th tool call of one call is within the turn ``limit``."""
    if count <= limit:
        return CheckResult.ok(TURN_LIMIT)
    return CheckResult.failed(
        TURN_LIMIT,
        ErrorType.TURN_LIMIT_REACHED,
        f"tool call {count} exceeds the limit of {limit}",
    )
