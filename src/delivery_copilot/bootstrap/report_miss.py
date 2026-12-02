"""Composition root of a reported miss and of the eval's read of reported misses (Story 5.8).

``copilot report-miss`` comes here: the run's Program is the one given, or the one whose
state records the run; the handler reloads the run's week through the source and appends the
entry to the Program's SQLite state. ``copilot eval`` reads the Program's person-caught
entries here: it never writes an entry and creates no state (a Program without state has
none).
"""

from __future__ import annotations

from pathlib import Path

import anyio

from delivery_contracts.error_log import ErrorLogEntry
from delivery_copilot.adapters.clock import SystemClock
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.report_miss import SourceFactory, handle_report_miss
from delivery_copilot.bootstrap.weekly_run import DEFAULT_RUNS_DIR, build_source, program_for_run
from delivery_copilot.domain.miss_reports import ReportMissCommand
from delivery_copilot.ports.clock import Clock


def report_miss_weekly(
    *,
    command: ReportMissCommand,
    program_id: str | None = None,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    source_factory: SourceFactory = build_source,
    clock: Clock | None = None,
) -> ErrorLogEntry:
    """Record the miss ``command`` on its run and return the Error Log entry.

    Without ``program_id`` the run's Program is found from the state.

    Raises:
        UnknownProgramError: If ``program_id`` is not a valid Program ID.
        UnknownRunError: If the run is not recorded (for the Program, or for any Program).
        StateError: If several Programs record the run, or the state cannot be used.
        SourceUnavailableError: If the source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        UnknownMissItemError: If the item is not known to the run.
    """
    state = SqliteState(runs_dir)
    program = program_for_run(state, command.run_id, program_id)
    run_clock = clock or SystemClock()

    async def report() -> ErrorLogEntry:
        return await handle_report_miss(
            command,
            program_id=program,
            state=state,
            source_factory=source_factory,
            clock=run_clock,
        )

    return anyio.run(report)


def reported_misses(
    program_id: str, runs_dir: Path = DEFAULT_RUNS_DIR
) -> tuple[ErrorLogEntry, ...]:
    """Return the Program's person-caught Error Log entries (SM-C3).

    It never writes an entry and creates no state; like every command, opening an existing
    state switches on WAL and applies pending migrations.
    """
    return SqliteState(runs_dir).person_caught_errors(program_id)
