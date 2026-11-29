"""Start a Weekly Run: check the Program and week, load the week, create the run (FR-9).

This slice of the AD-1 pipeline: the loaded week is validated (quarantine counted, failed
or turned-off operations recorded as data gaps), a run folder in review is created with its
run record, and the Run Report page is built, rendered and written into ``review/``
(FR-17, NFR-4). Later stories add the Fact Registry, analysts and gate.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.application.run_report import discover_sections
from delivery_copilot.domain.errors import (
    InvalidRequestError,
    UnknownProgramError,
    WeekOutOfRangeError,
)
from delivery_copilot.domain.run_report import ReportInputs, SectionSpec, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot, make_run_id
from delivery_copilot.ports.artifact import ArtifactPort
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.run_store import RunStorePort
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.trace import TracePort

logger = logging.getLogger(__name__)

FIRST_WEEK = 1

TracerFactory = Callable[[str], TracePort]
"""Builds the run's tracer from its run ID."""


@dataclass(frozen=True)
class StartedRun:
    """A run created in review: its record, folder, loaded week and Run Report page."""

    record: RunRecord
    run_folder: Path
    snapshot: WeekSnapshot
    report_path: Path


def _check_request(request: str | None) -> None:
    if request is not None and not request.strip():
        msg = "request must not be blank"
        raise InvalidRequestError(msg)


def _served_program(programs: tuple[Program, ...], program_id: str) -> Program:
    for program in programs:
        if program.program_id == program_id:
            return program
    served = ", ".join(sorted(program.program_id for program in programs)) or "none"
    msg = f"Program {program_id} is configured but the source does not serve it; served: {served}"
    raise UnknownProgramError(msg)


def _check_week(program: Program, week: int) -> None:
    if not FIRST_WEEK <= week <= program.weeks:
        msg = (
            f"week {week} is outside Program {program.program_id} "
            f"(weeks {FIRST_WEEK}-{program.weeks})"
        )
        raise WeekOutOfRangeError(msg)


async def start_weekly_run(  # noqa: PLR0913  # one keyword per port the use case needs
    *,
    config: ProgramConfig,
    week: int,
    request: str | None,
    source: SourcePort,
    run_store: RunStorePort,
    clock: Clock,
    tracer_factory: TracerFactory,
    renderer: ArtifactPort,
    sections: Sequence[SectionSpec] | None = None,
) -> StartedRun:
    """Start the Weekly Run of ``week``: load and validate it and create its run folder.

    Args:
        config: The validated Program config.
        week: The Program week to run.
        request: The DM's request, stored verbatim in the run record and not interpreted.
        source: Where the Program week is read.
        run_store: Writes the run folder.
        clock: Gives the run's start time, which makes its run ID.
        tracer_factory: Builds the run's tracer once the run ID exists.
        renderer: Renders the Run Report page.
        sections: The Run Report sections; discovered from the domain if None.

    Raises:
        InvalidRequestError: If ``request`` is given but blank.
        UnknownProgramError: If the source does not serve the configured Program.
        WeekOutOfRangeError: If ``week`` is outside the Program's weeks.
        SourceUnavailableError: If the source cannot be reached.
        RunFolderExistsError: If the run folder already exists.
        RunReportSectionError: If a Run Report section is malformed.
        RunReportTemplateError: If a Run Report section cannot be rendered.
    """
    _check_request(request)
    program = _served_program(await source.list_programs(), config.program_id)
    _check_week(program, week)
    started_at = clock.now()
    run_id = make_run_id(week, started_at)
    tracer = tracer_factory(run_id)
    try:
        snapshot = await source.load_week(program.program_id, week)
        record = RunRecord.from_snapshot(
            run_id=run_id,
            snapshot=snapshot,
            request=request,
            created_at=started_at,
            config=config,
        )
        inputs = ReportInputs(
            record=record, snapshot=snapshot, config=config, run_cost=tracer.cost_summary()
        )
        report = build_run_report(inputs, discover_sections() if sections is None else sections)
        html = renderer.render_run_report(report)  # before the folder: a failure leaves none
        run_folder = run_store.create_run(record)
        report_path = run_store.write_run_report(record, html)
    finally:
        tracer.flush()
    logger.info(
        "Run %s created: %d quarantined records, %d data gaps",
        run_id,
        snapshot.quarantined_count,
        len(snapshot.gaps),
        extra={
            "run_id": run_id,
            "quarantined_count": snapshot.quarantined_count,
            "gap_count": len(snapshot.gaps),
        },
    )
    return StartedRun(
        record=record, run_folder=run_folder, snapshot=snapshot, report_path=report_path
    )
