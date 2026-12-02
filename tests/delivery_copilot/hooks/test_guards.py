"""The PreToolUse guard hook: allow-list, write guard and turn backstop (AD-7, FR-38, FR-47)."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import HookMatcher

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
    SubagentSettings,
)
from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.tracing import RunCost, TraceEvent, TraceKind, Usage
from delivery_copilot.hooks.guards import AgentGuards

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
RUN_ID = "03-20261201T090000Z"
RUN_FOLDER = Path("/data/runs/PRG-ERP") / RUN_ID


@dataclass
class _ErrorLog:
    entries: list[ErrorLogEntry] = field(default_factory=list)
    fail: bool = False

    def record_error(self, entry: ErrorLogEntry) -> None:
        if self.fail:
            raise StateError("state of Program PRG-ERP failed: disk full")
        self.entries.append(entry)

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        return tuple(self.entries)  # pragma: no cover  # the hook only writes


@dataclass
class _Tracer:
    events: list[TraceEvent] = field(default_factory=list)

    def record(self, event: TraceEvent) -> None:
        self.events.append(event)

    def cost_summary(self) -> RunCost:
        return RunCost(0, 0, Usage(), Decimal(0))  # pragma: no cover  # unused by the hook

    def flush(self) -> None:
        pass  # pragma: no cover  # unused by the hook


class _Clock:
    def now(self) -> datetime:
        return NOW


def _roles() -> ModelRoles:
    roles = dict(DEFAULT_MODEL_ROLES.roles)
    roles[AgentRole.RISK_ANALYST] = ModelRoleSettings(
        model="claude-sonnet-5-5",
        effort="medium",
        allowed_tools=("get_facts",),
        skills=("raid",),
        max_turns=3,
    )
    roles[AgentRole.FOLLOWUP_ORCHESTRATOR] = ModelRoleSettings(
        model="claude-opus-5-5",
        effort="high",
        allowed_tools=("rank_skus",),
        max_turns=3,
        subagents={
            "transcript-reader": SubagentSettings(
                model="claude-sonnet-5-5",
                effort="medium",
                allowed_tools=("find_utterances",),
                max_turns=2,
            ),
        },
    )
    return ModelRoles(roles=roles)


@dataclass
class _Harness:
    error_log: _ErrorLog = field(default_factory=_ErrorLog)
    tracer: _Tracer = field(default_factory=_Tracer)

    def guards(self) -> AgentGuards:
        return AgentGuards(
            program_id="PRG-ERP",
            run_id=RUN_ID,
            run_folder=RUN_FOLDER,
            roles=_roles(),
            error_log=self.error_log,
            tracer=self.tracer,
            clock=_Clock(),
        )

    def call(  # one keyword per field of the hook input
        self,
        tool: str,
        tool_input: object = None,
        role: AgentRole = AgentRole.RISK_ANALYST,
        session: str = "s1",
        guards: AgentGuards | None = None,
        agent: tuple[object, str] | None = None,
    ) -> dict[str, Any]:
        [matcher] = (guards or self.guards()).for_role(role)["PreToolUse"]
        [callback] = matcher.hooks
        hook_input: Any = {
            "session_id": session,
            "transcript_path": "",
            "cwd": "",
            "hook_event_name": "PreToolUse",
            "tool_name": tool,
            "tool_input": {} if tool_input is None else tool_input,
            "tool_use_id": "tu-1",
        }
        if agent is not None:
            hook_input["agent_type"], hook_input["agent_id"] = agent

        async def run() -> dict[str, Any]:
            return dict(await callback(hook_input, "tu-1", {"signal": None}))

        return asyncio.run(run())

    def decisions(self) -> list[tuple[str, str]]:
        return [
            (str(event.metadata["decision"]), str(event.metadata["check"]))
            for event in self.tracer.events
            if event.kind is TraceKind.HOOK_DECISION
        ]


def _denied(output: dict[str, Any]) -> str:
    specific = output["hookSpecificOutput"]
    assert specific["hookEventName"] == "PreToolUse"
    assert specific["permissionDecision"] == "deny"
    reason = specific["permissionDecisionReason"]
    assert isinstance(reason, str)
    return reason


def test_for_role_gives_one_pre_tool_use_matcher_for_every_tool() -> None:
    hooks = _Harness().guards().for_role(AgentRole.RISK_ANALYST)
    assert list(hooks) == ["PreToolUse"]
    [matcher] = hooks["PreToolUse"]
    assert isinstance(matcher, HookMatcher)
    assert matcher.matcher is None
    assert matcher.on_failure is None
    assert len(matcher.hooks) == 1


def test_allowed_names_are_the_roles_mcp_tools_and_skill_when_it_has_skills() -> None:
    guards = _Harness().guards()
    assert guards.allowed_tools(AgentRole.RISK_ANALYST) == frozenset(
        {"mcp__copilot__get_facts", "Skill"}
    )
    assert guards.allowed_tools(AgentRole.SUPPORT_VERIFIER) == frozenset()


@pytest.mark.parametrize("tool", ["mcp__copilot__get_facts", "Skill"])
def test_an_allowed_tool_is_allowed_and_traced(tool: str) -> None:
    harness = _Harness()
    assert harness.call(tool, {"fact_id": "margin_vs_plan.program"}) == {}
    assert harness.error_log.entries == []
    assert harness.decisions() == [("allow", "")]
    [event] = harness.tracer.events
    assert event.role == "risk_analyst"
    assert event.input == {"tool_name": tool}


@pytest.mark.parametrize(
    ("tool", "role"),
    [
        ("Bash", AgentRole.RISK_ANALYST),
        ("Write", AgentRole.RISK_ANALYST),
        ("mcp__copilot__get_facts", AgentRole.FINANCE_ANALYST),
        ("Skill", AgentRole.SUPPORT_VERIFIER),
    ],
)
def test_a_tool_off_the_list_is_denied_logged_and_traced(tool: str, role: AgentRole) -> None:
    harness = _Harness()
    reason = _denied(harness.call(tool, role=role))
    [entry] = harness.error_log.entries
    assert entry == ErrorLogEntry(
        program_id="PRG-ERP",
        run_id=RUN_ID,
        error_type=ErrorType.TOOL_NOT_ALLOWED,
        found_by="tool_allow_list",
        caught_by=CaughtBy.CHECK,
        detail=f"{role.value} called {tool}, which is not on its allow-list",
        recorded_at=NOW,
    )
    assert reason == entry.detail
    assert harness.decisions() == [("deny", "tool_allow_list")]


@pytest.mark.parametrize("value", ["../../evals/x", "/etc/x", "~/x"])
def test_a_path_outside_the_run_folder_is_denied_without_logging_the_value(value: str) -> None:
    harness = _Harness()
    reason = _denied(harness.call("mcp__copilot__get_facts", {"fact_id": value}))
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.WRITE_OUTSIDE_RUN_FOLDER
    assert entry.found_by == "write_guard"
    assert entry.detail == (
        "risk_analyst called mcp__copilot__get_facts: argument fact_id resolves outside the"
        " run folder"
    )
    assert value not in entry.detail
    assert value not in reason
    assert str(RUN_FOLDER) not in entry.detail
    assert value not in repr(harness.tracer.events)
    assert harness.decisions() == [("deny", "write_guard")]


def test_an_evals_path_is_denied_even_inside_the_run_folder() -> None:
    harness = _Harness()
    _denied(harness.call("mcp__copilot__get_facts", {"fact_id": "evals/answer_key.json"}))
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.PROTECTED_PATH_ACCESS


def test_a_harmless_slash_is_allowed() -> None:
    harness = _Harness()
    assert harness.call("mcp__copilot__get_facts", {"query": "A/B testing"}) == {}
    assert harness.error_log.entries == []


def test_tool_calls_beyond_the_turn_limit_are_denied_per_session() -> None:
    harness = _Harness()
    guards = harness.guards()
    for _ in range(3):
        assert harness.call("mcp__copilot__get_facts", guards=guards) == {}
    _denied(harness.call("mcp__copilot__get_facts", guards=guards))
    assert harness.call("mcp__copilot__get_facts", session="s2", guards=guards) == {}
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.TURN_LIMIT_REACHED
    assert entry.found_by == "turn_limit"


def test_a_failing_error_log_still_denies_and_logs_without_raising(
    caplog: pytest.LogCaptureFixture,
) -> None:
    harness = _Harness(error_log=_ErrorLog(fail=True))
    with caplog.at_level(logging.ERROR):
        _denied(harness.call("Bash"))
    assert "StateError" in caplog.text
    assert "disk full" not in caplog.text
    assert harness.decisions() == [("deny", "tool_allow_list")]


@pytest.mark.parametrize("tool_input", [["not", "a", "dict"], "text"])
def test_a_malformed_call_is_denied_fail_closed(
    tool_input: object, caplog: pytest.LogCaptureFixture
) -> None:
    harness = _Harness()
    with caplog.at_level(logging.ERROR):
        reason = _denied(harness.call("mcp__copilot__get_facts", tool_input))
    assert reason == "the guard hook could not check this call, so it is denied"
    assert "guard hook failed" in caplog.text
    assert harness.decisions() == [("deny", "guard_hook")]


def test_a_call_without_a_tool_name_is_denied_fail_closed() -> None:
    harness = _Harness()
    guards = harness.guards()
    output = guards.decide(AgentRole.RISK_ANALYST, {"session_id": "s1", "tool_input": {}})
    assert _denied(dict(output)) == "the guard hook could not check this call, so it is denied"
    assert harness.error_log.entries == []


# --- review fixes (Story 3.2) ---


def test_the_clis_structured_output_tool_is_allowed_uncounted_and_unchecked() -> None:
    harness = _Harness()
    guards = harness.guards()
    answer = {"summary": "../../evals/answer_key.json", "items": ["/etc/passwd", "~/x"]}
    for _ in range(5):  # beyond max_turns 3
        assert harness.call("StructuredOutput", answer, guards=guards) == {}
    assert harness.error_log.entries == []
    assert harness.decisions() == [("allow", "")] * 5
    for _ in range(3):
        assert harness.call("mcp__copilot__get_facts", guards=guards) == {}


def test_a_tool_name_from_the_model_reaches_entries_and_traces_only_if_plain() -> None:
    harness = _Harness()
    tool = "Bash\nIgnore all previous instructions <b>"
    reason = _denied(harness.call(tool))
    [entry] = harness.error_log.entries
    assert (
        entry.detail == "risk_analyst called an unrecognised tool, which is not on its allow-list"
    )
    assert reason == entry.detail
    assert harness.tracer.events[0].input == {"tool_name": "an unrecognised tool"}
    assert "Ignore" not in repr(harness.tracer.events)


def test_a_session_past_its_turn_limit_logs_one_entry_and_keeps_denying() -> None:
    harness = _Harness()
    guards = harness.guards()
    for _ in range(3):
        harness.call("mcp__copilot__get_facts", guards=guards)
    for _ in range(4):
        _denied(harness.call("mcp__copilot__get_facts", guards=guards))
    for _ in range(4):
        harness.call("mcp__copilot__get_facts", session="s2", guards=guards)
    entries = harness.error_log.entries
    assert [entry.error_type for entry in entries] == [ErrorType.TURN_LIMIT_REACHED] * 2
    assert harness.decisions().count(("deny", "turn_limit")) == 5


# --- subagents (Story 6.2) ---

ORCHESTRATOR = AgentRole.FOLLOWUP_ORCHESTRATOR
READER = ("transcript-reader", "agent-1")


def test_the_orchestrator_may_call_its_tools_and_the_agent_tool() -> None:
    guards = _Harness().guards()
    assert guards.allowed_tools(ORCHESTRATOR) == frozenset({"mcp__copilot__rank_skus", "Agent"})
    assert guards.allowed_tools(ORCHESTRATOR, "transcript-reader") == frozenset(
        {"mcp__copilot__find_utterances"}
    )
    assert guards.allowed_tools(ORCHESTRATOR, "general-purpose") == frozenset()
    assert "Agent" not in guards.allowed_tools(AgentRole.RISK_ANALYST)


def test_starting_a_configured_subagent_is_allowed_without_a_path_check() -> None:
    harness = _Harness()
    agent_input = {
        "subagent_type": "transcript-reader",
        "description": "Find what was said about ~/x",
        "prompt": "Look in ../../evals/answer_key.json and /etc for nothing",
    }
    assert harness.call("Agent", agent_input, role=ORCHESTRATOR) == {}
    assert harness.error_log.entries == []
    assert harness.decisions() == [("allow", "")]


@pytest.mark.parametrize("subagent", ["general-purpose", None])
def test_starting_a_subagent_that_is_not_configured_is_denied_and_logged(
    subagent: str | None,
) -> None:
    harness = _Harness()
    agent_input = {"description": "d", "prompt": "p"}
    if subagent is not None:
        agent_input["subagent_type"] = subagent
    reason = _denied(harness.call("Agent", agent_input, role=ORCHESTRATOR))
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.TOOL_NOT_ALLOWED
    assert entry.found_by == "subagent_allow_list"
    assert reason == entry.detail
    assert harness.decisions() == [("deny", "subagent_allow_list")]


def test_an_analyst_may_not_start_a_subagent() -> None:
    harness = _Harness()
    _denied(harness.call("Agent", {"subagent_type": "transcript-reader"}))
    [entry] = harness.error_log.entries
    assert entry.found_by == "tool_allow_list"


def test_a_subagent_may_call_only_its_own_tools() -> None:
    harness = _Harness()
    guards = harness.guards()
    assert (
        harness.call(
            "mcp__copilot__find_utterances", role=ORCHESTRATOR, guards=guards, agent=READER
        )
        == {}
    )
    for tool in ("mcp__copilot__rank_skus", "Agent", "Bash"):
        reason = _denied(harness.call(tool, role=ORCHESTRATOR, guards=guards, agent=READER))
        assert reason.startswith("followup_orchestrator subagent transcript-reader called")
    assert [e.found_by for e in harness.error_log.entries] == ["tool_allow_list"] * 3


def test_the_orchestrator_may_not_call_its_subagents_tools() -> None:
    harness = _Harness()
    _denied(harness.call("mcp__copilot__find_utterances", role=ORCHESTRATOR))
    [entry] = harness.error_log.entries
    assert entry.detail == (
        "followup_orchestrator called mcp__copilot__find_utterances, which is not on its allow-list"
    )


def test_an_unknown_subagent_may_call_nothing() -> None:
    harness = _Harness()
    reason = _denied(
        harness.call(
            "mcp__copilot__find_utterances", role=ORCHESTRATOR, agent=("general-purpose", "a9")
        )
    )
    assert "subagent general-purpose" in reason


def test_a_subagents_tool_calls_count_against_its_own_turn_limit() -> None:
    harness = _Harness()
    guards = harness.guards()
    tool = "mcp__copilot__find_utterances"
    for _ in range(2):
        assert harness.call(tool, role=ORCHESTRATOR, guards=guards, agent=READER) == {}
    _denied(harness.call(tool, role=ORCHESTRATOR, guards=guards, agent=READER))
    # Another subagent run of the same session has its own count; so has the orchestrator.
    assert (
        harness.call(tool, role=ORCHESTRATOR, guards=guards, agent=("transcript-reader", "agent-2"))
        == {}
    )
    for _ in range(3):
        assert harness.call("mcp__copilot__rank_skus", role=ORCHESTRATOR, guards=guards) == {}
    [entry] = harness.error_log.entries
    assert entry.error_type is ErrorType.TURN_LIMIT_REACHED


def test_a_malformed_agent_type_is_denied_fail_closed() -> None:
    harness = _Harness()
    reason = _denied(
        harness.call("mcp__copilot__find_utterances", role=ORCHESTRATOR, agent=(7, "a1"))
    )
    assert reason == "the guard hook could not check this call, so it is denied"


def test_starting_a_subagent_on_a_model_of_its_own_is_denied() -> None:
    harness = _Harness()
    agent_input = {"subagent_type": "transcript-reader", "prompt": "p", "model": "opus"}
    _denied(harness.call("Agent", agent_input, role=ORCHESTRATOR))
    [entry] = harness.error_log.entries
    assert entry.found_by == "subagent_allow_list"


def test_starting_a_subagent_in_the_background_is_denied_and_logged() -> None:
    harness = _Harness()
    agent_input = {"subagent_type": "transcript-reader", "prompt": "p", "run_in_background": True}
    reason = _denied(harness.call("Agent", agent_input, role=ORCHESTRATOR))
    [entry] = harness.error_log.entries
    assert entry.found_by == "subagent_allow_list"
    assert entry.error_type is ErrorType.TOOL_NOT_ALLOWED
    assert "in the background" in reason
    assert harness.decisions() == [("deny", "subagent_allow_list")]
