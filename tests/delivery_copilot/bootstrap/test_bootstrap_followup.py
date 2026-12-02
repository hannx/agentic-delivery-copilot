"""The Follow-up composition root: the guarded orchestrator and ``ask_weekly`` (Story 6.2)."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import demo_fake_followup
import pytest
from demo_fake_followup import ask_demo, main
from demo_fake_run import run_demo_week

from delivery_contracts.error_log import ErrorType
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer
from delivery_copilot.agents.followup import build_followup_request
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.bootstrap.followup import ask_weekly
from delivery_copilot.bootstrap.llm import build_guarded_llm
from delivery_copilot.domain.errors import UnknownProgramError, UnknownRunError
from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.ports.llm import LLMCallError, LLMPort

START = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
FOLLOWUP_ID = "fu-20261202T100000Z"


class _Clock:
    def __init__(self, start: datetime = START) -> None:
        self.current = start

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    return load_program_config(repo_root / "config" / "programs", "PRG-ERP")


def _hook(options: Any, tool: str, tool_input: dict[str, Any], **agent: str) -> dict[str, Any]:
    [matcher] = options.hooks["PreToolUse"]
    [callback] = matcher.hooks
    hook_input: Any = {
        "session_id": "s1",
        "transcript_path": "",
        "cwd": "",
        "hook_event_name": "PreToolUse",
        "tool_name": tool,
        "tool_input": tool_input,
        "tool_use_id": "tu-1",
        **agent,
    }

    async def decide() -> dict[str, Any]:
        return dict(await callback(hook_input, "tu-1", {"signal": None}))

    return asyncio.run(decide())


def test_the_orchestrator_runs_on_opus_with_two_sonnet_readers_under_the_guards(
    tmp_path: Path, config: ProgramConfig
) -> None:
    state = SqliteState(tmp_path / "runs")
    context = AgentRunContext(
        program_id="PRG-ERP",
        run_id=FOLLOWUP_ID,
        run_folder=tmp_path / "runs" / "PRG-ERP" / "05-20261202T080000Z",
        tracer=RunTracer(InMemoryTraceSink(), Redactor.from_name_pools()),
    )
    port = build_guarded_llm(
        context,
        config=config,
        state=state,
        clock=_Clock(),
        mode="live",
        recordings_dir=tmp_path / "recordings",
    )
    assert isinstance(port, ClaudeSdkLLM)
    options = port.build_options(build_followup_request("{}\n\n<dm-request>Q</dm-request>"))
    assert options.model == "claude-opus-5-5"
    assert options.max_turns == 20
    assert options.setting_sources == []
    assert options.tools == ["Agent"]
    assert options.allowed_tools == [
        "mcp__copilot__rank_skus_by_blocked_uat_scenarios",
        "mcp__copilot__hours_by_work_item",
        "mcp__copilot__work_items_blocked_by_dependency",
        "mcp__copilot__find_utterances",
        "mcp__copilot__find_work_items",
        "Agent",
    ]
    assert options.agents is not None
    assert {name: agent.model for name, agent in options.agents.items()} == {
        "transcript-reader": "claude-sonnet-5-5",
        "work-item-reader": "claude-sonnet-5-5",
    }
    assert options.agents["transcript-reader"].tools == ["mcp__copilot__find_utterances"]
    # The run's guard hook applies to the orchestrator and, per subagent, to its readers.
    assert _hook(options, "Agent", {"subagent_type": "work-item-reader"}) == {}
    reader = {"agent_type": "transcript-reader", "agent_id": "a1"}
    assert _hook(options, "mcp__copilot__find_utterances", {"contains": "SKU"}, **reader) == {}
    denied = _hook(options, "mcp__copilot__hours_by_work_item", {}, **reader)
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    denied = _hook(options, "Agent", {"subagent_type": "general-purpose"})
    assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
    entries = state.error_log("PRG-ERP", FOLLOWUP_ID)
    assert [entry.error_type for entry in entries] == [ErrorType.TOOL_NOT_ALLOWED] * 2


def test_ask_weekly_finds_the_runs_program_and_answers(tmp_path: Path, repo_root: Path) -> None:
    runs = tmp_path / "runs"
    config_dir = repo_root / "config" / "programs"
    started = run_demo_week(week=5, runs_dir=runs, config_dir=config_dir, clock=_Clock())
    orchestrator = demo_fake_followup.FakeOrchestrator()
    answered = ask_demo(
        run_id=started.record.run_id,
        question="Which SKUs block most UAT scenarios?",
        runs_dir=runs,
        config_dir=config_dir,
        clock=_Clock(START + timedelta(hours=1)),
        orchestrator=orchestrator,
    )
    assert answered.answered
    assert len(orchestrator.requests) == 1
    assert orchestrator.tracer is not None
    assert answered.followup.program_id == "PRG-ERP"
    assert answered.report_path.is_file()
    assert answered.followup.agent_budget is not None
    assert answered.followup.agent_budget.cost_usd is not None


def test_ask_weekly_refuses_an_unknown_run_or_program(tmp_path: Path) -> None:
    with pytest.raises(UnknownRunError, match="is not recorded"):
        ask_weekly(run_id="05-20990101T000000Z", question="Q", runs_dir=tmp_path / "runs")
    with pytest.raises(UnknownProgramError):
        ask_weekly(
            run_id="05-20990101T000000Z",
            question="Q",
            program_id="../x",
            runs_dir=tmp_path / "runs",
        )
    assert not (tmp_path / "runs").exists()


def test_the_demo_script_prints_the_answer_and_the_page(
    tmp_path: Path, repo_root: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = tmp_path / "runs"
    started = run_demo_week(
        week=5, runs_dir=runs, config_dir=repo_root / "config" / "programs", clock=_Clock()
    )
    code = main(["--run", started.record.run_id, "--runs-dir", str(runs), "Which SKUs?"])
    out = capsys.readouterr().out
    assert code == 0
    assert "Question: Which SKUs?" in out
    assert "1. 8 of 40 SKUs" in out
    assert "Follow-up Run Report: " in out
    assert main(["--run", "05-20990101T000000Z", "--runs-dir", str(runs), "Q"]) == 1
    assert "is not recorded" in capsys.readouterr().err


def test_a_failing_fake_orchestrator_makes_the_demo_exit_one(
    tmp_path: Path, repo_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = tmp_path / "runs"
    started = run_demo_week(
        week=5, runs_dir=runs, config_dir=repo_root / "config" / "programs", clock=_Clock()
    )

    def failing(context: AgentRunContext) -> LLMPort:
        return demo_fake_followup.FakeOrchestrator(context.tracer, error=LLMCallError("boom"))

    monkeypatch.setattr(demo_fake_followup, "fake_orchestrator", failing)
    assert main(["--run", started.record.run_id, "--runs-dir", str(runs), "Q?"]) == 1
