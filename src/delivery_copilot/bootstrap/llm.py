"""Builds the LLMPort for a run: live, recording or offline replay (AD-14, FR-67).

:func:`build_guarded_llm` builds the port of one run's agent steps: the SDK adapter with
the run's guard hooks (allow-list, turn backstop, write guard, AD-7), the run's tracer and
the call timeout from the Program config.

In record mode the SDK adapter's tools are journaled, so each record keeps the tool calls
made inside its call, and replay runs them again on the plain tools (Story 7.1). A recording
may reuse calls already recorded elsewhere and keep every call it answers in a cache.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from claude_agent_sdk import SdkMcpTool

from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, ModelRoles
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM, HookFactory
from delivery_copilot.adapters.llm_recording import (
    CallRecordStore,
    RecordingLLM,
    ReplayLLM,
    journaled_tools,
)
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.hooks.guards import AgentGuards
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.state import ErrorLogPort
from delivery_copilot.ports.trace import TracePort

LLMMode = Literal["live", "record", "replay"]
"""``live`` calls the model; ``record`` also saves each call; ``replay`` only reads saves."""


def build_llm_port(  # noqa: PLR0913  # every adapter setting is a keyword
    mode: LLMMode,
    recordings_dir: Path,
    *,
    roles: ModelRoles = DEFAULT_MODEL_ROLES,
    tools: Sequence[SdkMcpTool[Any]] = PRODUCT_TOOLS,
    tracer: TracePort | None = None,
    hooks: HookFactory | None = None,
    call_timeout_seconds: float | None = None,
    redactor: Redactor | None = None,
    reuse_dirs: Sequence[Path] = (),
    cache_dir: Path | None = None,
) -> LLMPort:
    """Return the LLMPort for ``mode``, running agents in the product plugin directory.

    Args:
        mode: How model calls are made.
        recordings_dir: Where call records are written (record) or read (replay).
        roles: Model, effort, tools, Skills and turn limit per agent role.
        tools: Every in-process tool a role may be granted.
        tracer: Traces live agent and tool calls; replayed calls are not traced.
        hooks: Builds each role's SDK hooks (the run's guards); None adds none.
        call_timeout_seconds: Wall time after which a live call is stopped.
        redactor: Redacts a failed call's reason; the name pools and key shapes if None.
        reuse_dirs: Recordings whose calls a recording reuses instead of calling the model.
        cache_dir: Where a recording also keeps every call it answers; None for nowhere.

    Raises:
        ValueError: ``mode`` is not one of ``live``, ``record`` or ``replay``.
        LLMConfigError: The tools or roles are inconsistent, or a tool could reach people.
    """
    store = CallRecordStore(recordings_dir)
    if mode == "replay":
        return ReplayLLM(store, tools)
    if mode not in {"live", "record"}:
        raise ValueError(f"unknown LLM mode {mode!r}; expected live, record or replay")
    live = ClaudeSdkLLM(
        roles,
        AGENT_RUNTIME_DIR,
        tools=tools if mode == "live" else journaled_tools(tools),
        tracer=tracer,
        hooks=hooks,
        call_timeout_seconds=call_timeout_seconds,
        redactor=redactor,
    )
    if mode == "live":
        return live
    return RecordingLLM(
        live,
        store,
        reuse=tuple(CallRecordStore(directory) for directory in reuse_dirs),
        tools=tools,
        cache=None if cache_dir is None else CallRecordStore(cache_dir),
    )


def build_guarded_llm(  # noqa: PLR0913  # the run, its config and every port the guards use
    context: AgentRunContext,
    *,
    config: ProgramConfig,
    state: ErrorLogPort,
    clock: Clock,
    mode: LLMMode,
    recordings_dir: Path,
    redactor: Redactor | None = None,
    hook_clock: Clock | None = None,
    reuse_dirs: Sequence[Path] = (),
    cache_dir: Path | None = None,
) -> LLMPort:
    """Return the LLMPort of one run's agent steps, guarded by that run's hooks.

    ``redactor`` (built from the run's secret values) redacts a failed call's reason. The
    hooks read ``hook_clock`` (``clock`` if None): a recording gives them their own, so the
    run reads its clock as often as its replay, which runs no hook. ``reuse_dirs`` and
    ``cache_dir`` are passed to :func:`build_llm_port`.
    """
    guards = AgentGuards(
        program_id=context.program_id,
        run_id=context.run_id,
        run_folder=context.run_folder,
        roles=config.model_roles,
        error_log=state,
        tracer=context.tracer,
        clock=hook_clock or clock,
    )
    return build_llm_port(
        mode,
        recordings_dir,
        roles=config.model_roles,
        tracer=context.tracer,
        hooks=guards.for_role,
        call_timeout_seconds=config.run_budget.call_timeout_seconds,
        redactor=redactor,
        reuse_dirs=reuse_dirs,
        cache_dir=cache_dir,
    )
