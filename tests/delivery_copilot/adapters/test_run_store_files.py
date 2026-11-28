"""The file run store creates one new run folder with review/ and run.json (AD-14)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from delivery_copilot.adapters.run_store_files import RUN_RECORD_FILE, FileRunStore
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
