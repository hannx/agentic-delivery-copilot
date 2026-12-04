"""Composition root of a conversational pack edit: the only place its adapters are built (AD-2).

``copilot edit`` comes here. The run's Program is the one given, or the one whose state
records the run; its config is loaded and validated, and the editor's call goes through the
guarded LLMPort of the Weekly Run (same hooks, turn limits, tracing, redaction), built only
once the run is known to be editable, with the run's spend cap as the call's cap. The
versions are written under the run's ``review/pack/`` and the edit log into the Program's
SQLite state. The run's week is reloaded from its recorded source, so the new version is
checked as at finalisation and gets its .pptx and cover message.
"""

from __future__ import annotations

import functools
from collections.abc import Mapping
from pathlib import Path
from typing import Final

import anyio

from delivery_copilot.adapters.clock import SystemClock
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.adapters.steerco_pptx import PptxSteercoRenderer
from delivery_copilot.application.agent_steps import AgentRunContext, LLMFactory
from delivery_copilot.application.pack_edits import AppliedEdit, handle_pack_edit
from delivery_copilot.application.pack_review import load_pack_review
from delivery_copilot.application.weekly_run import TracerFactory
from delivery_copilot.bootstrap.llm import LLMMode, build_guarded_llm
from delivery_copilot.bootstrap.tracing import build_redactor, build_tracer
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_CONFIG_DIR,
    DEFAULT_RUNS_DIR,
    RECORDINGS_FOLDER,
    SourceFactory,
    build_source,
    program_for_run,
)
from delivery_copilot.domain.pack_edits import PackEditCommand
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.trace import TracePort

TRACE_SUFFIX: Final = "-pack-edit"
"""The edit is traced apart from the run's own trace."""


def edit_pack_weekly(  # noqa: PLR0913  # every collaborator is injectable for tests
    *,
    command: PackEditCommand,
    program_id: str | None = None,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    env: Mapping[str, str] | None = None,
    source_factory: SourceFactory = build_source,
    clock: Clock | None = None,
    tracer_factory: TracerFactory | None = None,
    llm_mode: LLMMode = "live",
    llm_factory: LLMFactory | None = None,
) -> AppliedEdit:
    """Apply the DM's edit ``command`` to its run's pack and return the applied edit.

    Without ``program_id`` the run's Program is found from the state. The call goes through
    a port guarded by the run's hooks (``llm_mode``), or through ``llm_factory`` when one is
    given (tests and the demo pass a fake model).

    Raises:
        UnknownProgramError: If ``program_id`` is not a valid Program ID.
        UnknownRunError: If the run is not recorded (for the Program, or for any Program).
        ProgramConfigError: If the Program config is missing or invalid.
        RunAlreadyFinalError: If the run is final.
        NoPackDraftError: If the run's pack has no version yet.
        SourceUnavailableError: If the run's source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        PackEditCallError: If the editor's call fails.
        PackEditRejectedError: If the edit names an unknown location or changes nothing.
        StateError: If the state cannot be used or several Programs record the run.
    """
    state = SqliteState(runs_dir)
    program = program_for_run(state, command.run_id, program_id)
    config = load_program_config(config_dir, program)
    run_clock = clock or SystemClock()
    store = FileRunStore(runs_dir)
    build_llm = llm_factory or functools.partial(
        build_guarded_llm,
        config=config,
        state=state,
        clock=run_clock,
        mode=llm_mode,
        recordings_dir=runs_dir / RECORDINGS_FOLDER,
        redactor=build_redactor(env),
    )
    tracers: list[TracePort] = []

    def editor(record: RunRecord) -> LLMPort:
        tracer = (tracer_factory or (lambda rid: build_tracer(rid, env)))(
            f"{record.run_id}{TRACE_SUFFIX}"
        )
        tracers.append(tracer)
        context = AgentRunContext(
            program_id=record.program_id,
            run_id=record.run_id,
            run_folder=store.run_folder(record),
            tracer=tracer,
        )
        return build_llm(context)

    async def edit() -> AppliedEdit:
        return await handle_pack_edit(
            command,
            program_id=program,
            state=state,
            store=store,
            llm_factory=editor,
            clock=run_clock,
            review_loader=functools.partial(
                load_pack_review,
                state=state,
                source_factory=source_factory,
                artifact=PptxSteercoRenderer(),
            ),
            max_budget_usd=config.run_budget.max_budget_usd,
        )

    try:
        return anyio.run(edit)
    finally:
        for tracer in tracers:
            tracer.flush()
