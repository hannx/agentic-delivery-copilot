"""The Loaded data section: every source dataset, its counts and whether it loaded.

It reports gaps, so it reads no dataset itself and no gap marks it incomplete.
"""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from delivery_contracts.boundary import validate_records
from delivery_contracts.program import Workstream
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.source import DATASET_MODELS, SourceOperation
from delivery_copilot.domain.report_section_loaded_data import SECTION, LoadedDatasetRow
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.runs import GapReason, RunRecord, SourceGap, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
WORKSTREAM = {"workstream_id": "WS-FIN", "program_id": "PRG-ERP", "name": "Finance"}


def _inputs(repo_root: Path, snapshot: WeekSnapshot) -> ReportInputs:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    cost = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
    return ReportInputs(record=record, snapshot=snapshot, config=config, run_cost=cost)


def test_section_is_loaded_data_last_on_the_page_and_never_incomplete() -> None:
    assert SECTION.key == "loaded_data"
    assert SECTION.title == "Loaded data"
    assert SECTION.order == 900
    assert SECTION.datasets == ()


def test_rows_show_loaded_partial_and_missing_datasets_in_interface_order(
    repo_root: Path,
) -> None:
    workstreams = validate_records(Workstream, [WORKSTREAM, {"name": 3}], source="workstreams")
    gap = SourceGap(
        operation=SourceOperation.GET_TRANSCRIPTS,
        datasets=("transcripts",),
        reason=GapReason.DISABLED,
    )
    snapshot = WeekSnapshot(
        program_id="PRG-ERP", week=3, datasets={"workstreams": workstreams}, gaps=(gap,)
    )
    rows = SECTION.build(_inputs(repo_root, snapshot))["rows"]
    assert isinstance(rows, tuple)
    assert len(rows) == len(DATASET_MODELS)
    assert rows[0] == LoadedDatasetRow(
        dataset="program",
        source="Program",
        valid_count=None,
        quarantined_count=None,
        state="Missing",
    )
    assert rows[1] == LoadedDatasetRow(
        dataset="workstreams",
        source="Program",
        valid_count=1,
        quarantined_count=1,
        state="Partial",
    )
    assert rows[-1] == LoadedDatasetRow(
        dataset="transcripts",
        source="Transcripts",
        valid_count=None,
        quarantined_count=None,
        state="Missing",
    )


def test_a_dataset_without_quarantine_is_loaded(repo_root: Path) -> None:
    workstreams = validate_records(Workstream, [WORKSTREAM], source="workstreams")
    snapshot = WeekSnapshot(
        program_id="PRG-ERP", week=3, datasets={"workstreams": workstreams}, gaps=()
    )
    rows = SECTION.build(_inputs(repo_root, snapshot))["rows"]
    assert isinstance(rows, tuple)
    assert rows[1] == LoadedDatasetRow(
        dataset="workstreams",
        source="Program",
        valid_count=1,
        quarantined_count=0,
        state="Loaded",
    )
