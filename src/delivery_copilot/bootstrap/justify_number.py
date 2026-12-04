"""Composition root of a number justification: the only place its adapters are built (AD-2)."""

from __future__ import annotations

from pathlib import Path

from delivery_copilot.adapters.clock import SystemClock
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.number_justifications import (
    RecordedJustification,
    handle_number_justification,
)
from delivery_copilot.bootstrap.weekly_run import DEFAULT_RUNS_DIR, program_for_run
from delivery_copilot.domain.number_justifications import JustifyNumberCommand
from delivery_copilot.ports.clock import Clock


def justify_number_weekly(
    *,
    command: JustifyNumberCommand,
    program_id: str | None = None,
    runs_dir: Path = DEFAULT_RUNS_DIR,
    clock: Clock | None = None,
) -> RecordedJustification:
    """Record the justification ``command`` on its run in review and update its Run Report.

    Without ``program_id`` the run's Program is found from the state.

    Raises:
        CopilotError: As :func:`handle_number_justification`; or if ``program_id`` is not a
            valid Program ID, or the run is recorded for no Program or for several.
    """
    state = SqliteState(runs_dir)
    return handle_number_justification(
        command,
        program_id=program_for_run(state, command.run_id, program_id),
        state=state,
        run_store=FileRunStore(runs_dir),
        renderer=HtmlRunReportRenderer(),
        clock=clock or SystemClock(),
    )
