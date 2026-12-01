"""Run Report section: this run's Error Log entries (FR-45, AD-17)."""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.domain.report_section_error_log import (
    NO_ENTRIES_TEXT,
    SECTION,
    ErrorLogRow,
)
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
RUN_ID = "03-20261201T090000Z"
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _entry(run_id: str = RUN_ID, refs: tuple[str, ...] = ()) -> ErrorLogEntry:
    return ErrorLogEntry(
        program_id="PRG-ERP",
        run_id=run_id,
        error_type=ErrorType.TOOL_NOT_ALLOWED,
        source_refs=refs,
        found_by="tool_allow_list",
        caught_by=CaughtBy.CHECK,
        detail="risk_analyst called Bash, which is not on its allow-list",
        recorded_at=NOW,
    )


def _inputs(config: ProgramConfig, entries: tuple[ErrorLogEntry, ...]) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=3, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, error_log=entries
    )


def test_section_is_last_and_reads_no_dataset() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order, SECTION.datasets) == (
        "error_log",
        "Error Log",
        950,
        (),
    )


def test_no_entries_says_so(config: ProgramConfig) -> None:
    assert SECTION.build(_inputs(config, ())) == {"rows": (), "empty_text": NO_ENTRIES_TEXT}


def test_rows_show_this_runs_entries_in_order(config: ProgramConfig) -> None:
    entries = (_entry(refs=("INT-402", "INT-7")), _entry(run_id="02-20261124T090000Z"), _entry())
    data = SECTION.build(_inputs(config, entries))
    assert data["rows"] == (
        ErrorLogRow(
            error_type="tool_not_allowed",
            found_by="tool_allow_list",
            caught_by="check",
            source_refs="INT-402, INT-7",
            detail="risk_analyst called Bash, which is not on its allow-list",
        ),
        ErrorLogRow(
            error_type="tool_not_allowed",
            found_by="tool_allow_list",
            caught_by="check",
            source_refs="-",
            detail="risk_analyst called Bash, which is not on its allow-list",
        ),
    )
