"""Reporting a miss on a recorded run: the I/O matrix of Story 5.8, on a stored demo week.

A Weekly Run of week 5 is made once with the fake analysts (``scripts/demo_fake_run.py``) and
copied for each test. The handler reloads the week through the in-process MCP source and
appends to the run's real SQLite state; no model is called.
"""

from __future__ import annotations

import hashlib
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

import anyio
import pytest
from demo_fake_followup import ask_demo
from demo_fake_run import in_process_source, run_demo_week

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.report_miss import handle_report_miss
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR, finalise_weekly
from delivery_copilot.domain.errors import (
    SourceChangedError,
    UnknownMissItemError,
    UnknownRunError,
)
from delivery_copilot.domain.miss_reports import ReportMissCommand
from delivery_copilot.ports.source import SourcePort

STARTED = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
REPORTED = datetime(2026, 12, 2, 11, 0, tzinfo=UTC)
NOTE = "The vendor lead said this, not the client"


class _Clock:
    def __init__(self, start: datetime) -> None:
        self.current = start

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


@dataclass(frozen=True)
class _Stored:
    runs: Path
    run_id: str


@pytest.fixture(scope="module")
def stored_week(tmp_path_factory: pytest.TempPathFactory) -> _Stored:
    runs = tmp_path_factory.mktemp("stored") / "runs"
    started = run_demo_week(
        week=5, runs_dir=runs, config_dir=DEFAULT_CONFIG_DIR, clock=_Clock(STARTED)
    )
    return _Stored(runs, started.record.run_id)


@pytest.fixture
def week(stored_week: _Stored, tmp_path: Path) -> _Stored:
    runs = tmp_path / "runs"
    shutil.copytree(stored_week.runs, runs)
    return _Stored(runs, stored_week.run_id)


def _hashes(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


def _command(
    run_id: str, item_id: str = "TR-05-2-U02", error_type: ErrorType = ErrorType.WRONG_SPEAKER
) -> ReportMissCommand:
    return ReportMissCommand(run_id=run_id, error_type=error_type, item_id=item_id, note=NOTE)


def _report(
    week: _Stored,
    command: ReportMissCommand,
    source_factory: Callable[[SourceConfig], SourcePort] = in_process_source,
) -> ErrorLogEntry:
    async def report() -> ErrorLogEntry:
        return await handle_report_miss(
            command,
            program_id="PRG-ERP",
            state=SqliteState(week.runs),
            source_factory=source_factory,
            clock=_Clock(REPORTED - timedelta(seconds=1)),
        )

    return anyio.run(report)


def _person_entries(week: _Stored) -> tuple[ErrorLogEntry, ...]:
    return SqliteState(week.runs).person_caught_errors("PRG-ERP")


def _run_folder(week: _Stored) -> Path:
    return week.runs / "PRG-ERP" / week.run_id


def test_a_miss_on_a_run_in_review_appends_one_person_caught_entry(week: _Stored) -> None:
    state = SqliteState(week.runs)
    before = state.error_log("PRG-ERP", week.run_id)
    folder = _hashes(_run_folder(week))

    entry = _report(week, _command(week.run_id))

    assert entry == ErrorLogEntry(
        program_id="PRG-ERP",
        run_id=week.run_id,
        error_type=ErrorType.WRONG_SPEAKER,
        source_refs=("TR-05-2-U02",),
        found_by="Delivery Manager",
        caught_by=CaughtBy.PERSON,
        detail=(
            "The Delivery Manager reported a wrong_speaker on TR-05-2-U02 that the checks missed"
        ),
        recorded_at=REPORTED,
        note=NOTE,
    )
    assert state.error_log("PRG-ERP", week.run_id) == (*before, entry)
    assert _person_entries(week) == (entry,)
    assert _hashes(_run_folder(week)) == folder


def test_a_miss_on_a_final_run_is_recorded_and_leaves_the_run_folder_untouched(
    week: _Stored,
) -> None:
    finalise_weekly(run_id=week.run_id, runs_dir=week.runs, clock=_Clock(STARTED))
    folder = _hashes(_run_folder(week))

    entry = _report(week, _command(week.run_id, "SIG-005-001", ErrorType.UNSUPPORTED_CLAIM))

    assert _person_entries(week) == (entry,)
    assert _hashes(_run_folder(week)) == folder


@pytest.mark.parametrize("item_id", ["margin_vs_plan.program", "WS-FIN", "FIN-484"])
def test_a_fact_review_item_or_record_of_the_run_can_be_named(week: _Stored, item_id: str) -> None:
    entry = _report(week, _command(week.run_id, item_id, ErrorType.NUMBER_MISMATCH))
    assert entry.source_refs == (item_id,)


def test_an_unknown_item_records_nothing(week: _Stored) -> None:
    with pytest.raises(UnknownMissItemError) as caught:
        _report(week, _command(week.run_id, "WI-NOPE"))
    assert str(caught.value) == (
        f"WI-NOPE is not a record, Signal, Review Item or fact of run {week.run_id}; "
        "nothing was recorded"
    )
    assert _person_entries(week) == ()


def test_an_unknown_run_records_nothing(week: _Stored) -> None:
    with pytest.raises(UnknownRunError, match="05-20990101T000000Z is not recorded"):
        _report(week, _command("05-20990101T000000Z"))
    assert _person_entries(week) == ()


def test_a_fact_added_by_a_followup_of_the_run_can_be_named(week: _Stored) -> None:
    answered = ask_demo(
        run_id=week.run_id,
        question="Which SKUs block most UAT scenarios?",
        runs_dir=week.runs,
        config_dir=DEFAULT_CONFIG_DIR,
        clock=_Clock(REPORTED - timedelta(hours=1)),
    )
    assert "pareto_sku_count.program" in answered.followup.new_fact_ids

    entry = _report(
        week, _command(week.run_id, "pareto_sku_count.program", ErrorType.NUMBER_MISMATCH)
    )

    assert _person_entries(week) == (entry,)


def test_a_changed_source_records_nothing(week: _Stored) -> None:
    def without_transcripts(config: SourceConfig) -> SourcePort:
        disabled = (SourceOperation.GET_TRANSCRIPTS,)
        return in_process_source(config.model_copy(update={"disabled_operations": disabled}))

    with pytest.raises(SourceChangedError):
        _report(week, _command(week.run_id), without_transcripts)
    assert _person_entries(week) == ()
