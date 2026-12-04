"""The eval's week runner and helpers: Weekly Runs in a given runs root, agent parts, HEAD tag."""

from __future__ import annotations

import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from demo_fake_followup import FakeOrchestrator
from mcp import Client

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.adapters.trace_langfuse import LangfuseTraceSink
from delivery_copilot.adapters.trace_run import RunTracer
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap import eval_run
from delivery_copilot.bootstrap import weekly_run as bootstrap_weekly_run
from delivery_copilot.bootstrap.eval_run import (
    DEFAULT_EVAL_ROOT,
    EvalFollowupAsker,
    EvalWeekRunner,
    head_is_tagged,
    weekly_agent_parts,
)
from delivery_copilot.bootstrap.tracing import build_redactor, build_tracer
from delivery_copilot.bootstrap.weekly_run import weekly_agent_steps
from delivery_copilot.domain.errors import UnknownProgramError
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.trace import TracePort
from mcp_delivery_data.server import create_server

START = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)


class _TickingClock:
    def __init__(self) -> None:
        self.current = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def _in_process_source(config: SourceConfig) -> SourcePort:
    server = create_server()
    return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)


def _tracer(run_id: str) -> TracePort:
    return build_tracer(run_id, env={})


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def test_default_eval_root_is_git_ignored_eval_runs(repo_root: Path) -> None:
    assert repo_root / "eval_runs" == DEFAULT_EVAL_ROOT
    assert "/eval_runs/" in (repo_root / ".gitignore").read_text().splitlines()


def test_runs_and_finalises_weeks_in_the_given_runs_root(config_dir: Path, tmp_path: Path) -> None:
    scope = tmp_path / "eval" / "dev-r1"
    scope.mkdir(parents=True)
    runner = EvalWeekRunner(
        config_dir=config_dir,
        env={},
        source_factory=_in_process_source,
        clock=_TickingClock(),
        tracer_factory=_tracer,
        agent_steps=(),
    )

    first = runner.run_week(program_id="PRG-ERP", week=1, runs_dir=scope)
    runner.finalise(run_id=first.record.run_id, program_id="PRG-ERP", runs_dir=scope)
    second = runner.run_week(program_id="PRG-ERP", week=2, runs_dir=scope)

    assert first.run_folder.parent == (scope / "PRG-ERP").resolve()
    assert second.history.previous is not None
    assert second.history.previous.run_id == first.record.run_id
    assert (scope / "PRG-ERP" / "state.sqlite3").is_file()
    state = SqliteState(scope)
    stored = state.stored_run("PRG-ERP", first.record.run_id)
    assert stored is not None
    assert stored.status == "final"


def test_the_weekly_run_runs_the_three_analysts(config_dir: Path) -> None:
    config = load_program_config(config_dir, "PRG-ERP")

    steps = weekly_agent_steps(config)
    assert [(step.part, step.role) for step in steps] == [
        ("risk", AgentRole.RISK_ANALYST),
        ("finance", AgentRole.FINANCE_ANALYST),
        ("scope", AgentRole.SCOPE_ANALYST),
    ]
    assert weekly_agent_parts("PRG-ERP", config_dir) == ("risk", "finance", "scope")


def test_the_eval_runner_passes_its_agent_steps_and_model(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    passed: dict[str, Any] = {}

    def fake_run_weekly(**kwargs: Any) -> StartedRun:
        passed.update(kwargs)
        raise UnknownProgramError("stop here")

    monkeypatch.setattr(eval_run, "run_weekly", fake_run_weekly)
    factory = object()
    runner = EvalWeekRunner(config_dir=config_dir, agent_steps=(), llm_factory=factory)  # type: ignore[arg-type]  # a marker, never called
    with pytest.raises(UnknownProgramError):
        runner.run_week(program_id="PRG-ERP", week=1, runs_dir=tmp_path)
    assert passed["agent_steps"] == ()
    assert passed["llm_factory"] is factory
    with pytest.raises(UnknownProgramError):
        EvalWeekRunner(config_dir=config_dir).run_week(
            program_id="PRG-ERP", week=1, runs_dir=tmp_path
        )
    assert passed["agent_steps"] is None
    assert passed["draft_pack"] is False  # the eval pays for no pack


def test_the_weekly_run_and_the_eval_read_one_agent_step_list(
    config_dir: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sentinel: tuple[Any, ...] = (object(),)
    passed: dict[str, Any] = {}

    async def fake_start(**kwargs: Any) -> StartedRun:
        passed.update(kwargs)
        raise UnknownProgramError("stop here")

    monkeypatch.setattr(bootstrap_weekly_run, "weekly_agent_steps", lambda config: sentinel)
    monkeypatch.setattr(bootstrap_weekly_run, "start_weekly_run", fake_start)
    with pytest.raises(UnknownProgramError):
        bootstrap_weekly_run.run_weekly(
            program_id="PRG-ERP",
            week=1,
            config_dir=config_dir,
            runs_dir=tmp_path / "runs",
            env={},
            source_factory=_in_process_source,
            clock=_TickingClock(),
            tracer_factory=_tracer,
        )

    assert passed["agent_steps"] is sentinel


def _git(cwd: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=cwd,
        check=True,
        capture_output=True,
        env={"GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(cwd)},
    )


def test_head_is_tagged_reads_the_tags_of_head(tmp_path: Path) -> None:
    _git(tmp_path, "init", "-q")
    _git(
        tmp_path,
        "-c",
        "user.name=Eval",
        "-c",
        "user.email=eval@example.invalid",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "init",
    )

    assert head_is_tagged(tmp_path) is False
    _git(tmp_path, "tag", "prompts-frozen")
    assert head_is_tagged(tmp_path) is True


def test_head_is_not_tagged_outside_a_repository(tmp_path: Path) -> None:
    assert head_is_tagged(tmp_path / "missing") is False


def test_a_code_only_runner_keeps_its_options_but_runs_no_agent_step(tmp_path: Path) -> None:
    runner = EvalWeekRunner(config_dir=tmp_path, env={}, llm_mode="replay")

    code_only = runner.code_only()

    assert code_only.agent_steps == ()
    assert (code_only.config_dir, code_only.env, code_only.llm_mode) == (tmp_path, {}, "replay")
    assert runner.agent_steps is None


QUESTION = "Which 20% of SKUs block 80% of UAT scenarios?"


class _FakeObservation:
    id = "root"

    def end(self) -> _FakeObservation:
        return self


class _FakeLangfuse:
    """A Langfuse client that only builds trace URLs; no network."""

    def __init__(self, *, url_error: Exception | None = None) -> None:
        self.url_error = url_error

    def create_trace_id(self, *, seed: str | None = None) -> str:
        return f"t-{seed}"

    # Any: mirrors the real client's keyword arguments.
    def start_observation(self, **kwargs: Any) -> _FakeObservation:
        return _FakeObservation()

    def flush(self) -> None:
        """Send nothing."""

    def get_trace_url(self, *, trace_id: str | None = None) -> str | None:
        if self.url_error is not None:
            raise self.url_error
        return f"https://langfuse.invalid/trace/{trace_id}"


def _fake_orchestrator(context: AgentRunContext) -> LLMPort:
    return FakeOrchestrator(context.tracer)


def _week_10(config_dir: Path, scope: Path) -> str:
    runner = EvalWeekRunner(
        config_dir=config_dir,
        env={},
        source_factory=_in_process_source,
        clock=_TickingClock(),
        tracer_factory=_tracer,
        agent_steps=(),
    )
    started = runner.run_week(program_id="PRG-ERP", week=10, runs_dir=scope)
    runner.finalise(run_id=started.record.run_id, program_id="PRG-ERP", runs_dir=scope)
    return started.record.run_id


def _asker(config_dir: Path, **options: Any) -> EvalFollowupAsker:
    return EvalFollowupAsker(
        config_dir=config_dir,
        env={},
        source_factory=_in_process_source,
        clock=_TickingClock(),
        llm_factory=_fake_orchestrator,
        **options,
    )


def test_the_followup_asker_asks_on_a_run_of_the_scope(config_dir: Path, tmp_path: Path) -> None:
    scope = tmp_path / "eval" / "dev-r1"
    scope.mkdir(parents=True)
    run_id = _week_10(config_dir, scope)

    record, trace_link = _asker(config_dir).ask(
        program_id="PRG-ERP", run_id=run_id, runs_dir=scope, question=QUESTION
    )

    assert record.answered
    assert record.run_id == run_id
    assert record.run_status == "final"
    assert record.question == QUESTION
    assert trace_link is None
    assert (scope / "PRG-ERP" / run_id / record.folder / "followup.json").is_file()


@pytest.mark.parametrize(
    ("client", "expected"),
    [
        (_FakeLangfuse(), "https://langfuse.invalid/trace/t-fu-"),
        (_FakeLangfuse(url_error=RuntimeError("down")), None),
    ],
)
def test_the_followup_asker_reads_the_langfuse_trace_url(
    config_dir: Path, tmp_path: Path, client: _FakeLangfuse, expected: str | None
) -> None:
    scope = tmp_path / "eval" / "dev-r1"
    scope.mkdir(parents=True)
    run_id = _week_10(config_dir, scope)

    def langfuse_tracer(followup_id: str) -> TracePort:
        return RunTracer(LangfuseTraceSink(client, followup_id), build_redactor({}))

    record, trace_link = _asker(config_dir, tracer_factory=langfuse_tracer).ask(
        program_id="PRG-ERP", run_id=run_id, runs_dir=scope, question=QUESTION
    )

    assert record.answered
    if expected is None:
        assert trace_link is None
    else:
        assert trace_link == f"{expected}{record.followup_id[3:]}"
