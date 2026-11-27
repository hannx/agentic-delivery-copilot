"""Builds the LLMPort for a run: live, recording or offline replay (AD-14, FR-67)."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

from claude_agent_sdk import SdkMcpTool

from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, ModelRoles
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.llm_recording import CallRecordStore, RecordingLLM, ReplayLLM
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.trace import TracePort

LLMMode = Literal["live", "record", "replay"]
"""``live`` calls the model; ``record`` also saves each call; ``replay`` only reads saves."""


def build_llm_port(
    mode: LLMMode,
    recordings_dir: Path,
    roles: ModelRoles = DEFAULT_MODEL_ROLES,
    tools: Sequence[SdkMcpTool[Any]] = (),
    tracer: TracePort | None = None,
) -> LLMPort:
    """Return the LLMPort for ``mode``, running agents in the product plugin directory.

    Args:
        mode: How model calls are made.
        recordings_dir: Where call records are written (record) or read (replay).
        roles: Model, effort, tools and Skills per agent role.
        tools: Every in-process tool a role may be granted.
        tracer: Traces live agent and tool calls; replayed calls are not traced.

    Raises:
        ValueError: ``mode`` is not one of ``live``, ``record`` or ``replay``.
    """
    store = CallRecordStore(recordings_dir)
    if mode == "replay":
        return ReplayLLM(store)
    if mode not in {"live", "record"}:
        raise ValueError(f"unknown LLM mode {mode!r}; expected live, record or replay")
    live = ClaudeSdkLLM(roles, AGENT_RUNTIME_DIR, tools=tools, tracer=tracer)
    return live if mode == "live" else RecordingLLM(live, store)
