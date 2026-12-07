"""Composition root of the Weekly Run: the only place its adapters are built (AD-2).

The Program config is loaded and validated first, so an invalid or unknown Program fails
before any source is built or read. Secrets are read only here, from an explicit
environment mapping (default ``os.environ``, AD-11).
"""

from __future__ import annotations

import functools
import logging
import re
from collections.abc import Callable, Mapping, Sequence
from pathlib import Path
from typing import Final

import anyio

from delivery_contracts.program_config import SIMPLE_NAME_PATTERN, ProgramConfig, SourceConfig
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.clock import SystemClock
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.adapters.steerco_pptx import PptxSteercoRenderer
from delivery_copilot.adapters.trace_file import trace_file_path
from delivery_copilot.application.agent_steps import AgentStep, LLMFactory
from delivery_copilot.application.final_pack import build_final_pack
from delivery_copilot.application.finalise import FinalisedRun, finalise_run
from delivery_copilot.application.finance_analyst import finance_analyst_step
from delivery_copilot.application.overrides import RecordedOverride, handle_override
from delivery_copilot.application.pack_review import load_pack_review
from delivery_copilot.application.risk_analyst import risk_analyst_step
from delivery_copilot.application.run_pack import PackDrafter
from delivery_copilot.application.scope_analyst import scope_analyst_step
from delivery_copilot.application.weekly_run import StartedRun, TracerFactory, start_weekly_run
from delivery_copilot.bootstrap.llm import LLMMode, build_guarded_llm
from delivery_copilot.bootstrap.support_verifier import (
    DEFAULT_SUPPORT_AGREEMENT,
    build_support_verifier,
)
from delivery_copilot.bootstrap.tracing import build_redactor, build_tracer, install_log_redaction
from delivery_copilot.domain.errors import StateError, UnknownProgramError, UnknownRunError
from delivery_copilot.domain.override_commands import OverrideCommand
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.trace import TracePort

REPO_ROOT: Final = Path(__file__).resolve().parents[3]
DEFAULT_CONFIG_DIR: Final = REPO_ROOT / "config" / "programs"
"""Where ``<program_id>.toml`` Program configs live."""
DEFAULT_RUNS_DIR: Final = REPO_ROOT / "runs"
"""Root of the run folders ``runs/<program>/<run_id>/``."""
RECORDINGS_FOLDER: Final = "recordings"
"""Folder under the runs root where recorded agent calls are kept (record and replay)."""
LOG_FORMAT: Final = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_SIMPLE_NAME: Final = re.compile(SIMPLE_NAME_PATTERN)

SourceFactory = Callable[[SourceConfig], SourcePort]
"""Builds the SourcePort from the Program's source config."""


def build_source(config: SourceConfig) -> SourcePort:
    """Return the MCP source that runs the configured module over stdio."""
    return McpSource.stdio(
        config.module,
        config.args,
        timeout_seconds=config.timeout_seconds,
        disabled_operations=config.disabled_operations,
    )


def weekly_agent_steps(config: ProgramConfig) -> tuple[AgentStep, ...]:
    """Return the agent steps of the Weekly Run of ``config``'s Program: the three analysts.

    The Weekly Run and the eval read this one list, so the eval knows whether a run makes
    model calls. The steps run in parallel, in this order for their results: risk, finance,
    scope (Story 3.8).
    """
    del config  # every Program runs the same analysts; their roles come from its config
    return (risk_analyst_step(), finance_analyst_step(), scope_analyst_step())


def with_disabled_operations(
    config: ProgramConfig, operations: Sequence[SourceOperation]
) -> ProgramConfig:
    """Return the effective config: ``operations`` added to the source's disabled ones.

    Each operation appears once, configured ones first; the new source config is validated
    again. With no operations, ``config`` itself is returned.

    Raises:
        pydantic.ValidationError: If an operation is not a week operation.
    """
    if not operations:
        return config
    source = config.source
    disabled = tuple(dict.fromkeys((*source.disabled_operations, *operations)))
    effective = SourceConfig.model_validate(
        {**source.model_dump(), "disabled_operations": disabled}
    )
    return config.model_copy(update={"sources": (effective,)})


def configure_logging(
    env: Mapping[str, str] | None = None, logger: logging.Logger | None = None
) -> None:
    """Log at INFO to stderr, with names and secret values redacted (FR-43).

    Args:
        env: Where secret values are read; ``os.environ`` if None.
        logger: The logger to configure; the root logger if None.
    """
    target = logger or logging.getLogger()
    if not target.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        target.addHandler(handler)
    target.setLevel(logging.INFO)
    install_log_redaction(build_redactor(env), target)


def run_weekly(  # noqa: PLR0913  # every collaborator is injectable for tests
    *,
    program_id: str,
    week: int,
    request: str | None = None,
    config_dir: Path = DEFAULT_CONFIG_DIR,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    env: Mapping[str, str] | None = None,
    source_factory: SourceFactory = build_source,
    clock: Clock | None = None,
    tracer_factory: TracerFactory | None = None,
    disabled_operations: Sequence[SourceOperation] = (),
    llm_mode: LLMMode = "live",
    agent_steps: Sequence[AgentStep] | None = None,
    llm_factory: LLMFactory | None = None,
    draft_pack: bool = True,
    support_agreement: Path = DEFAULT_SUPPORT_AGREEMENT,
    trace_export: Path | None = None,
) -> StartedRun:
    """Start the Weekly Run of ``week`` for ``program_id`` and return the created run.

    ``disabled_operations`` are turned off for this run on top of the configured ones; the
    run record holds the effective source config and its fingerprint. With ``agent_steps``
    None the run makes the Weekly Run's analyst calls (:func:`weekly_agent_steps`); ``()``
    makes it code-only. The calls go through a port guarded by the run's hooks
    (``llm_mode``), or through ``llm_factory`` when one is given (tests pass a fake model).
    The support verifier judges the analysts' Claims; its verdicts are provisional unless
    ``support_agreement`` holds an agreement measured with its current version. A run with
    analyst calls then drafts the SteerCo Pack, unless ``draft_pack`` is False. With
    ``trace_export`` the run's redacted trace is also written to
    ``<trace_export>/<run_id>.trace.json`` (:func:`trace_export_file`), unless
    ``tracer_factory`` replaces the default tracer.

    Raises:
        ProgramConfigError: If the Program config is missing or invalid.
        UnknownProgramError: If the Program is not configured or not served.
        WeekOutOfRangeError: If the week is outside the Program.
        SourceUnavailableError: If the source cannot be reached.
        RunFolderExistsError: If the run folder already exists.
        InvalidRequestError: If ``request`` is blank.
        StateError: If the Program's state cannot be read or written.
    """
    config = with_disabled_operations(
        load_program_config(config_dir, program_id), disabled_operations
    )
    source = source_factory(config.source)

    def default_tracer(run_id: str) -> TracePort:
        return build_tracer(run_id, env, export_dir=trace_export)

    state = SqliteState(runs_dir)
    run_store = FileRunStore(runs_dir)
    run_clock = clock or SystemClock()
    drafter = PackDrafter(state, run_store, PptxSteercoRenderer(), run_clock)
    run_llm_factory = llm_factory or functools.partial(
        build_guarded_llm,
        config=config,
        state=state,
        clock=run_clock,
        mode=llm_mode,
        recordings_dir=runs_dir / RECORDINGS_FOLDER,
        redactor=build_redactor(env),
    )

    async def start() -> StartedRun:
        return await start_weekly_run(
            config=config,
            week=week,
            request=request,
            source=source,
            run_store=run_store,
            state=state,
            clock=run_clock,
            tracer_factory=tracer_factory or default_tracer,
            renderer=HtmlRunReportRenderer(),
            agent_steps=weekly_agent_steps(config) if agent_steps is None else tuple(agent_steps),
            llm_factory=run_llm_factory,
            support_verifier=build_support_verifier(config, support_agreement),
            pack_drafter=drafter if draft_pack else None,
        )

    return anyio.run(start)


def trace_export_file(export_dir: Path, run_id: str) -> Path:
    """Return where ``copilot run --trace-export`` writes the trace of run ``run_id``.

    It exists so the CLI can name the file without importing an adapter, which the import
    contract forbids (only bootstrap reaches adapters).
    """
    return trace_file_path(export_dir, run_id)


def _program_of_run(state: SqliteState, run_id: str) -> str:
    programs = state.programs_with_run(run_id)
    if not programs:
        msg = f"run {run_id} is not recorded in any Program's state under {state.runs_root}"
        raise UnknownRunError(msg)
    if len(programs) > 1:
        msg = (
            f"run {run_id} is recorded for several Programs: {', '.join(programs)}; give --program"
        )
        raise StateError(msg)
    return programs[0]


def _program(state: SqliteState, run_id: str, program_id: str | None) -> str:
    """The Program given, checked to be a Program ID, or the one whose state records the run."""
    if program_id is not None and not _SIMPLE_NAME.fullmatch(program_id):
        msg = f"Program {program_id!r} is not a valid Program ID"
        raise UnknownProgramError(msg)
    return program_id if program_id is not None else _program_of_run(state, run_id)


def program_for_run(state: SqliteState, run_id: str, program_id: str | None) -> str:
    """Return ``program_id`` checked, or the one Program whose state records ``run_id``.

    Raises:
        UnknownProgramError: If ``program_id`` is not a valid Program ID.
        UnknownRunError: If no Program records the run.
        StateError: If several Programs record the run.
    """
    return _program(state, run_id, program_id)


def finalise_weekly(
    *,
    run_id: str,
    program_id: str | None = None,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    source_factory: SourceFactory = build_source,
    clock: Clock | None = None,
) -> FinalisedRun:
    """Finalise run ``run_id``; without ``program_id`` its Program is found from the state.

    A run with a SteerCo Pack is finalised once the pack is ready; its week is then reloaded
    from its recorded source. A run without one reads no source. No model is called.

    Raises:
        UnknownProgramError: If ``program_id`` is not a valid Program ID.
        UnknownRunError: If the run is not recorded (for the Program, or for any Program).
        StateError: If several Programs record the run, or the state cannot be used.
        RunAlreadyFinalError: If the run is already final.
        WeekAlreadyFinalError: If another run of its week is final.
        StaleComparisonError: If its previous final week has changed since it was made.
        RunFolderExistsError: If the run already has a ``final/`` folder.
        PackNotReadyError: If its SteerCo Pack fails a readiness check.
        SourceUnavailableError: If the source of a run with a pack cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
    """
    state = SqliteState(runs_dir)
    run_store = FileRunStore(runs_dir)
    program = _program(state, run_id, program_id)
    loader = functools.partial(
        load_pack_review,
        state=state,
        source_factory=source_factory,
        artifact=PptxSteercoRenderer(),
    )
    build = functools.partial(build_final_pack, state=state, store=run_store, review_loader=loader)
    return finalise_run(
        program_id=program,
        run_id=run_id,
        state=state,
        run_store=run_store,
        clock=clock or SystemClock(),
        pack_builder=lambda stored: anyio.run(build, stored),
    )


def override_weekly(
    *,
    command: OverrideCommand,
    program_id: str | None = None,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    clock: Clock | None = None,
) -> RecordedOverride:
    """Record the Override ``command`` on its run in review and update its Run Report page.

    Without ``program_id`` the run's Program is found from the state.

    Raises:
        UnknownProgramError: If ``program_id`` is not a valid Program ID.
        UnknownRunError: If the run is not recorded (for the Program, or for any Program).
        StateError: If several Programs record the run, or the state cannot be used.
        RunAlreadyFinalError: If the run is already final.
        UnknownOverrideTargetError: If the target is not one of the run's Review Items.
        RunNotInReviewError: If the run has no Run Report page in review.
        RunReportRegenerationError: If the page has no Overrides section to update.
    """
    state = SqliteState(runs_dir)
    return handle_override(
        command,
        program_id=_program(state, command.run_id, program_id),
        state=state,
        run_store=FileRunStore(runs_dir),
        renderer=HtmlRunReportRenderer(),
        clock=clock or SystemClock(),
    )
