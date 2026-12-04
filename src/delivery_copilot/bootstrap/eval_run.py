"""Composition-root parts of ``copilot eval``: Weekly Runs in a throwaway runs root (AD-4).

The eval runs each week through the same ``run_weekly`` and ``finalise_weekly`` as the
product, with the runs root pointed at the eval's own scope folder, so its SQLite state is
fresh and the Program's ``runs/`` is never touched. The eval's Follow-up case asks its
question through the product's ``ask_weekly`` on a run of that scope, and reads the
Follow-up's Langfuse trace URL when there is one. Nothing here imports ``evals``: the CLI
passes these parts to the eval command.
"""

from __future__ import annotations

import logging
import shutil
import subprocess
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Final

from delivery_copilot.adapters.clock import SystemClock
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.trace_langfuse import LangfuseTraceSink
from delivery_copilot.adapters.trace_run import RunTracer
from delivery_copilot.application.agent_steps import AgentStep, LLMFactory
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.weekly_run import StartedRun, TracerFactory
from delivery_copilot.bootstrap.followup import ask_weekly
from delivery_copilot.bootstrap.llm import LLMMode
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_CONFIG_DIR,
    REPO_ROOT,
    SourceFactory,
    build_source,
    finalise_weekly,
    run_weekly,
    weekly_agent_steps,
)
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

DEFAULT_EVAL_ROOT: Final = REPO_ROOT / "eval_runs"
"""Root of the eval folders ``eval_runs/<eval_id>/`` (git-ignored)."""
GIT_TIMEOUT_SECONDS: Final = 10


@dataclass(frozen=True)
class EvalWeekRunner:
    """Runs and finalises one Program week with a given runs root (the eval's state scope).

    ``agent_steps`` None runs the Weekly Run's analysts (as the product does); ``()`` runs
    code-only. ``llm_factory`` replaces the guarded model (tests pass a fake).
    """

    config_dir: Path = DEFAULT_CONFIG_DIR
    env: Mapping[str, str] | None = None
    source_factory: SourceFactory = build_source
    clock: Clock | None = None
    tracer_factory: TracerFactory | None = None
    llm_mode: LLMMode = "live"
    agent_steps: Sequence[AgentStep] | None = None
    llm_factory: LLMFactory | None = None

    def run_week(self, *, program_id: str, week: int, runs_dir: Path) -> StartedRun:
        """Start the Weekly Run of ``week`` with ``runs_dir`` as its runs root."""
        return run_weekly(
            program_id=program_id,
            week=week,
            config_dir=self.config_dir,
            runs_dir=runs_dir,
            env=self.env,
            source_factory=self.source_factory,
            clock=self.clock,
            tracer_factory=self.tracer_factory,
            llm_mode=self.llm_mode,
            agent_steps=self.agent_steps,
            llm_factory=self.llm_factory,
            draft_pack=False,  # the eval scores Signals: no pack is paid for
        )

    def code_only(self) -> EvalWeekRunner:
        """This runner without agent steps (``copilot eval --code-only``): no model call."""
        return replace(self, agent_steps=())

    def finalise(self, *, run_id: str, program_id: str, runs_dir: Path) -> FinalisedRun:
        """Finalise run ``run_id`` as recorded: no Overrides and no pack, so nothing is checked."""
        return finalise_weekly(
            run_id=run_id, program_id=program_id, runs_dir=runs_dir, clock=self.clock
        )


@dataclass(frozen=True)
class EvalFollowupAsker:
    """Asks the eval's Follow-up question on a run of a given runs root (the eval's scope).

    It runs the product's Follow-up (``ask_weekly``) unchanged; ``llm_factory`` replaces the
    guarded model (tests pass a fake orchestrator).
    """

    config_dir: Path = DEFAULT_CONFIG_DIR
    env: Mapping[str, str] | None = None
    source_factory: SourceFactory = build_source
    clock: Clock | None = None
    tracer_factory: TracerFactory | None = None
    llm_mode: LLMMode = "live"
    llm_factory: LLMFactory | None = None

    def ask(
        self, *, program_id: str, run_id: str, runs_dir: Path, question: str
    ) -> tuple[FollowupRecord, str | None]:
        """Ask ``question`` on run ``run_id``; return the Follow-up and its trace URL, if any.

        Raises:
            CopilotError: As ``ask_weekly`` does (unknown run, source changed, ...).
        """
        tracers: list[TracePort] = []
        base = self.tracer_factory or (lambda followup_id: build_tracer(followup_id, self.env))

        def tracer_factory(followup_id: str) -> TracePort:
            tracer = base(followup_id)
            tracers.append(tracer)
            return tracer

        answered = ask_weekly(
            run_id=run_id,
            question=question,
            program_id=program_id,
            config_dir=self.config_dir,
            runs_dir=runs_dir,
            env=self.env,
            source_factory=self.source_factory,
            clock=self.clock,
            tracer_factory=tracer_factory,
            llm_mode=self.llm_mode,
            llm_factory=self.llm_factory,
        )
        return answered.followup, _trace_url(tracers)


def _trace_url(tracers: Sequence[TracePort]) -> str | None:
    """The Langfuse trace URL of the first tracer that sends to Langfuse; None otherwise."""
    for tracer in tracers:
        if isinstance(tracer, RunTracer) and isinstance(tracer.sink, LangfuseTraceSink):
            try:
                return tracer.sink.trace_url()
            except Exception as error:  # a missing link must never fail the eval (NFR-4)
                logger.warning("Could not read the Follow-up trace URL: %s", type(error).__name__)
                return None
    return None


def weekly_agent_parts(program_id: str, config_dir: Path = DEFAULT_CONFIG_DIR) -> tuple[str, ...]:
    """Return the parts of the Program's Weekly Run that call the model; empty for none.

    Raises:
        ProgramConfigError: If the Program config is missing or invalid.
        UnknownProgramError: If the Program is not configured.
    """
    config = load_program_config(config_dir, program_id)
    return tuple(step.part for step in weekly_agent_steps(config))


def head_is_tagged(repo_root: Path = REPO_ROOT) -> bool:
    """Whether the checked-out commit of ``repo_root`` carries a tag ("frozen", AD-12).

    Anything that stops git from answering (no git, no repository) counts as not tagged.
    """
    git = shutil.which("git")
    if git is None or not repo_root.is_dir():
        return False
    try:
        result = subprocess.run(  # noqa: S603  # fixed arguments, no shell, no caller text
            [git, "tag", "--points-at", "HEAD"],
            cwd=repo_root,
            capture_output=True,
            text=True,
            check=False,
            timeout=GIT_TIMEOUT_SECONDS,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        logger.warning("Could not read the tags of HEAD: %s", type(error).__name__)
        return False
    return result.returncode == 0 and bool(result.stdout.strip())


def system_clock() -> Clock:
    """Return the wall clock the eval names its folder with."""
    return SystemClock()
