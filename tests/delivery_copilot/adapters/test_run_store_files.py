"""The file run store creates one new run folder with review/ and run.json (AD-14)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters.run_store_files import (
    RUN_RECORD_FILE,
    RUN_REPORT_FILE,
    FileRunStore,
)
from delivery_copilot.domain.errors import RunFolderExistsError
from delivery_copilot.domain.runs import DatasetLoad, RunRecord

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)


def _record(**overrides: object) -> RunRecord:
    values: dict[str, object] = {
        "run_id": "03-20261127T090507Z",
        "program_id": "PRG-ERP",
        "week": 3,
        "request": "Weekly cut",
        "created_at": NOW,
        "datasets": (DatasetLoad(name="work_items", valid_count=5, quarantined_count=0),),
        "gaps": (),
        "source": SourceConfig(module="mcp_delivery_data.server"),
        "config_sha256": "0" * 64,
    }
    values.update(overrides)
    return RunRecord.model_validate(values)


def test_creates_review_folder_and_run_record(tmp_path: Path) -> None:
    folder = FileRunStore(tmp_path / "runs").create_run(_record())
    assert folder == (tmp_path / "runs" / "PRG-ERP" / "03-20261127T090507Z").resolve()
    assert (folder / "review").is_dir()
    saved = json.loads((folder / RUN_RECORD_FILE).read_text())
    assert saved["request"] == "Weekly cut"
    assert saved["status"] == "review"
    assert RunRecord.model_validate_json((folder / RUN_RECORD_FILE).read_text()) == _record()


def test_existing_run_folder_is_refused_and_left_alone(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path)
    folder = store.create_run(_record())
    before = (folder / RUN_RECORD_FILE).read_text()
    with pytest.raises(RunFolderExistsError):
        store.create_run(_record(request="Another"))
    assert (folder / RUN_RECORD_FILE).read_text() == before


def test_a_folder_that_resolves_outside_the_runs_root_is_refused(tmp_path: Path) -> None:
    root = tmp_path / "runs"
    root.mkdir()
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    (root / "PRG-ERP").symlink_to(outside)
    with pytest.raises(ValueError, match="outside"):
        FileRunStore(root).create_run(_record())
    assert list(outside.iterdir()) == []


def test_path_shaped_names_are_refused_even_if_a_record_is_built_unchecked(
    tmp_path: Path,
) -> None:
    record = _record().model_copy(update={"program_id": ".."})
    with pytest.raises(ValueError, match="simple name"):
        FileRunStore(tmp_path / "runs").create_run(record)
    assert not (tmp_path / "runs").exists()


def test_writes_the_run_report_into_review(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    folder = store.create_run(_record())
    path = store.write_run_report(_record(), "<!DOCTYPE html>\n<p>caf\u00e9</p>\n")
    assert path == folder / "review" / RUN_REPORT_FILE
    assert RUN_REPORT_FILE == "run-report.html"
    assert path.read_text(encoding="utf-8") == "<!DOCTYPE html>\n<p>caf\u00e9</p>\n"


def test_the_run_report_replaces_an_earlier_draft_in_review(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path)
    store.create_run(_record())
    store.write_run_report(_record(), "old")
    assert store.write_run_report(_record(), "new").read_text() == "new"


def test_the_run_report_needs_an_existing_run_folder(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        FileRunStore(tmp_path).write_run_report(_record(), "page")


def test_the_run_report_refuses_path_shaped_names(tmp_path: Path) -> None:
    record = _record().model_copy(update={"run_id": "../escape"})
    with pytest.raises(ValueError, match="simple name"):
        FileRunStore(tmp_path).write_run_report(record, "page")
