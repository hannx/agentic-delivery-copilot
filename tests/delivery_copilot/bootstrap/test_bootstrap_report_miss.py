"""The composition root of a reported miss and the eval's read of reported misses (Story 5.8)."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo_fake_run import in_process_source, run_demo_week

from delivery_contracts.error_log import CaughtBy, ErrorType
from delivery_copilot.adapters.state_sqlite import STATE_FILE
from delivery_copilot.bootstrap.report_miss import report_miss_weekly, reported_misses
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR
from delivery_copilot.domain.errors import UnknownProgramError, UnknownRunError
from delivery_copilot.domain.miss_reports import ReportMissCommand

START = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)


class _Clock:
    def __init__(self) -> None:
        self.current = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def _command(run_id: str) -> ReportMissCommand:
    return ReportMissCommand(
        run_id=run_id, error_type=ErrorType.WRONG_SPEAKER, item_id="TR-05-2-U02", note="Vendor"
    )


def test_a_miss_is_recorded_on_the_runs_program_and_read_back_by_the_eval(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    run_id = run_demo_week(
        week=5, runs_dir=runs, config_dir=DEFAULT_CONFIG_DIR, clock=_Clock()
    ).record.run_id

    entry = report_miss_weekly(
        command=_command(run_id), runs_dir=runs, source_factory=in_process_source, clock=_Clock()
    )

    assert (entry.program_id, entry.caught_by) == ("PRG-ERP", CaughtBy.PERSON)
    assert reported_misses("PRG-ERP", runs) == (entry,)
    # The entry is append-only like every Error Log entry (AD-4).
    with closing(sqlite3.connect(runs / "PRG-ERP" / STATE_FILE)) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE error_log SET entry_json = '{}'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM error_log WHERE entry_id > 0")
    assert reported_misses("PRG-ERP", runs) == (entry,)


def test_an_unknown_run_or_program_records_nothing_and_creates_no_state(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    with pytest.raises(UnknownRunError):
        report_miss_weekly(command=_command("05-20261202T090001Z"), runs_dir=runs)
    with pytest.raises(UnknownRunError):
        report_miss_weekly(
            command=_command("05-20261202T090001Z"), program_id="PRG-ERP", runs_dir=runs
        )
    with pytest.raises(UnknownProgramError):
        report_miss_weekly(command=_command("05-20261202T090001Z"), program_id="../x")
    assert not runs.exists()


def test_reported_misses_of_a_program_without_state_are_none_and_create_nothing(
    tmp_path: Path,
) -> None:
    assert reported_misses("PRG-ERP", tmp_path / "runs") == ()
    assert not (tmp_path / "runs").exists()
