"""Composition root of the Follow-up Run: the only place its adapters are built (AD-2).

``copilot ask`` comes here. The run's Program is the one given, or the one whose state records
the run; its config is loaded and validated, then the Follow-up runs through the guarded
LLMPort of the Weekly Run (same hooks, spend cap, turn limits, tracing, redaction) with the
Follow-up ID as its run ID. Secrets are read only here, from an explicit environment mapping.
"""

from __future__ import annotations

import functools
from collections.abc import Mapping
from pathlib import Path

import anyio

from delivery_copilot.adapters.clock import SystemClock
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.followup_report_html import HtmlFollowupReportRenderer
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.agent_steps import LLMFactory
from delivery_copilot.application.followup import (
    AnsweredFollowup,
    FollowupQuestion,
    SourceFactory,
    ask_followup,
)
from delivery_copilot.application.weekly_run import TracerFactory
from delivery_copilot.bootstrap.llm import LLMMode, build_guarded_llm
from delivery_copilot.bootstrap.support_verifier import (
    DEFAULT_SUPPORT_AGREEMENT,
    build_support_verifier,
)
from delivery_copilot.bootstrap.tracing import build_redactor, build_tracer
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_CONFIG_DIR,
    DEFAULT_RUNS_DIR,
    RECORDINGS_FOLDER,
    build_source,
    program_for_run,
)
from delivery_copilot.ports.clock import Clock


def ask_weekly(  # noqa: PLR0913  # every collaborator is injectable for tests
    *,
    run_id: str,
    question: str,
    program_id: str | None = None,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    env: Mapping[str, str] | None = None,
    source_factory: SourceFactory = build_source,
    clock: Clock | None = None,
    tracer_factory: TracerFactory | None = None,
    llm_mode: LLMMode = "live",
    llm_factory: LLMFactory | None = None,
    support_agreement: Path = DEFAULT_SUPPORT_AGREEMENT,
) -> AnsweredFollowup:
    """Ask ``question`` on run ``run_id`` and return the finished Follow-up.

    Without ``program_id`` the run's Program is found from the state. The calls go through a
    port guarded by the Follow-up's hooks (``llm_mode``), or through ``llm_factory`` when one
    is given (tests and the demo pass a fake model). ``support_agreement`` is the support
    verifier's measured agreement, as in the Weekly Run.

    Raises:
        UnknownProgramError: If ``program_id`` is not a valid Program ID.
        UnknownRunError: If the run is not recorded (for the Program, or for any Program).
        ProgramConfigError: If the Program config is missing or invalid.
        InvalidRequestError: If the question is blank.
        SourceUnavailableError: If the source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        StateError: If the state cannot be used or several Programs record the run.
    """
    state = SqliteState(runs_dir)
    program = program_for_run(state, run_id, program_id)
    config = load_program_config(config_dir, program)
    run_clock = clock or SystemClock()
    run_llm_factory = llm_factory or functools.partial(
        build_guarded_llm,
        config=config,
        state=state,
        clock=run_clock,
        mode=llm_mode,
        recordings_dir=runs_dir / RECORDINGS_FOLDER,
        redactor=build_redactor(env),
    )

    async def ask() -> AnsweredFollowup:
        return await ask_followup(
            FollowupQuestion(program_id=program, run_id=run_id, question=question),
            config=config,
            source_factory=source_factory,
            state=state,
            run_store=FileRunStore(runs_dir),
            clock=run_clock,
            tracer_factory=tracer_factory or (lambda fid: build_tracer(fid, env)),
            renderer=HtmlFollowupReportRenderer(),
            llm_factory=run_llm_factory,
            support_verifier=build_support_verifier(config, support_agreement),
        )

    return anyio.run(ask)
