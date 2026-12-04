"""The file run store creates one new run folder with review/ and run.json (AD-14)."""

from __future__ import annotations

import hashlib
import json
import stat
from collections.abc import Mapping
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sample_pack_draft import sample_draft

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.facts import Fact, FactUnit, SourceReference
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_copilot.adapters.run_store_files import (
    FINAL_FOLDER,
    FOLLOWUP_FILE,
    FOLLOWUP_REPORT_FILE,
    MANIFEST_FILE,
    PACK_FOLDER,
    RUN_RECORD_FILE,
    RUN_REPORT_FILE,
    FileRunStore,
)
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.errors import (
    NoPackDraftError,
    RunFolderExistsError,
    RunNotInReviewError,
    UnknownRunError,
)
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.domain.history import SignalStatus, TrackedSignal
from delivery_copilot.domain.pack_versions import PackVersion, RenderedPack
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


def test_run_folder_names_the_folder_without_creating_it(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    folder = store.run_folder(_record())
    assert folder == (tmp_path / "runs" / "PRG-ERP" / "03-20261127T090507Z").resolve()
    assert not folder.exists()
    assert store.create_run(_record()) == folder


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


FINALISED = datetime(2026, 11, 28, 17, 0, tzinfo=UTC)
SIGNALS = (
    TrackedSignal(
        Signal(
            signal_id="SIG-003-001",
            category=SignalCategory.DATA_QUALITY,
            anchors=SignalAnchors(work_item_ids=("WI-1",)),
            citations=(WorkItemCitation(work_item_id="WI-1"),),
            week=3,
            level=RiskLevel.LOW,
            description="Duplicate Work Items",
        ),
        SignalStatus.ONGOING,
    ),
)
FACTS = (
    Fact.model_validate(
        {
            "fact_id": "margin_vs_plan.program",
            "value": Decimal("-1.005"),
            "unit": FactUnit.MONEY,
            "currency": "EUR",
            "sources": (SourceReference(dataset="contract", record_ids=("CTR-001",)),),
        }
    ),
)


def _in_review(tmp_path: Path) -> tuple[FileRunStore, RunRecord, Path]:
    store = FileRunStore(tmp_path / "runs")
    record = _record()
    folder = store.create_run(record)
    store.write_run_report(record, "<html>week 3</html>")
    return store, record, folder


def _finalise(
    store: FileRunStore, record: RunRecord, pack_files: Mapping[str, bytes] | None = None
) -> Path:
    return store.finalise_run(
        record,
        signals=SIGNALS,
        facts=FACTS,
        finalised_at=FINALISED,
        pack_files=pack_files or {},
    )


def test_the_packs_files_are_final_with_their_hashes(tmp_path: Path) -> None:
    store, record, _ = _in_review(tmp_path)
    final = _finalise(store, record, {"steerco-pack.pptx": b"deck"})
    assert (final / "steerco-pack.pptx").read_bytes() == b"deck"
    manifest = json.loads((final / MANIFEST_FILE).read_text(encoding="utf-8"))
    assert manifest["files"]["steerco-pack.pptx"] == hashlib.sha256(b"deck").hexdigest()


def test_a_pack_file_never_leaves_the_final_folder(tmp_path: Path) -> None:
    store, record, folder = _in_review(tmp_path)
    with pytest.raises(ValueError, match="not a file name"):
        _finalise(store, record, {"../steerco-pack.pptx": b"deck"})
    assert (folder / "review").is_dir()
    assert not (folder / FINAL_FOLDER).exists()


def test_finalising_writes_final_with_four_files_and_removes_review(tmp_path: Path) -> None:
    store, record, folder = _in_review(tmp_path)
    final = _finalise(store, record)
    assert final == folder / FINAL_FOLDER
    assert sorted(path.name for path in final.iterdir()) == [
        "fact-registry.json",
        "manifest.json",
        "run-report.html",
        "signals.json",
    ]
    assert not (folder / "review").exists()
    assert (final / RUN_REPORT_FILE).read_text(encoding="utf-8") == "<html>week 3</html>"
    assert sorted(path.name for path in folder.iterdir()) == [FINAL_FOLDER, RUN_RECORD_FILE]


def test_the_manifest_names_the_run_and_hashes_every_file(tmp_path: Path) -> None:
    store, record, _ = _in_review(tmp_path)
    final = _finalise(store, record)
    manifest = json.loads((final / MANIFEST_FILE).read_text(encoding="utf-8"))
    assert manifest["run_id"] == record.run_id
    assert manifest["program_id"] == "PRG-ERP"
    assert manifest["week"] == 3
    assert manifest["status"] == "final"
    assert manifest["finalised_at"] == "2026-11-28T17:00:00+00:00"
    assert sorted(manifest["files"]) == ["fact-registry.json", "run-report.html", "signals.json"]
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((final / name).read_bytes()).hexdigest() == digest


def test_signals_and_facts_are_written_exactly(tmp_path: Path) -> None:
    store, record, _ = _in_review(tmp_path)
    final = _finalise(store, record)
    signals = json.loads((final / "signals.json").read_text(encoding="utf-8"))
    assert signals["run_id"] == record.run_id
    [entry] = signals["signals"]
    assert entry["status"] == "ongoing"
    assert Signal.model_validate(entry["signal"]) == SIGNALS[0].signal
    facts = json.loads((final / "fact-registry.json").read_text(encoding="utf-8"))
    assert [Fact.model_validate(fact) for fact in facts["facts"]] == list(FACTS)
    [fact] = facts["facts"]
    assert fact["value"] == "-1.005"
    assert fact["audience"] == "internal"
    assert fact["sources"] == [
        {"dataset": "contract", "record_ids": ["CTR-001"], "workstream_id": None}
    ]


def test_final_files_are_read_only(tmp_path: Path) -> None:
    store, record, _ = _in_review(tmp_path)
    final = _finalise(store, record)
    for path in final.iterdir():
        assert not path.stat().st_mode & (stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH)


def test_an_existing_final_folder_is_never_overwritten(tmp_path: Path) -> None:
    store, record, folder = _in_review(tmp_path)
    (folder / FINAL_FOLDER).mkdir()
    with pytest.raises(RunFolderExistsError, match="final"):
        _finalise(store, record)
    assert (folder / "review" / RUN_REPORT_FILE).is_file()
    assert [path.name for path in folder.iterdir() if path.name.startswith(".")] == []


def test_a_run_without_its_review_page_cannot_be_finalised(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    record = _record()
    folder = store.create_run(record)
    with pytest.raises(RunNotInReviewError, match=record.run_id):
        _finalise(store, record)
    assert not (folder / FINAL_FOLDER).exists()
    assert [path.name for path in folder.iterdir() if path.name.startswith(".")] == []


def test_a_failed_write_leaves_no_temporary_folder_and_keeps_review(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store, record, folder = _in_review(tmp_path)

    def refuse(self: Path, target: Path) -> Path:
        raise OSError("disk full")

    monkeypatch.setattr(Path, "rename", refuse)
    with pytest.raises(OSError, match="disk full"):
        _finalise(store, record)
    assert sorted(path.name for path in folder.iterdir()) == ["review", RUN_RECORD_FILE]


def test_the_review_page_is_read_back_exactly(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    store.write_run_report(_record(), "<!DOCTYPE html>\n<p>café</p>\n")
    assert store.read_run_report(_record()) == "<!DOCTYPE html>\n<p>café</p>\n"


def test_a_run_without_a_review_page_has_none_to_read(tmp_path: Path) -> None:
    store, record, _ = _in_review(tmp_path)
    with pytest.raises(RunNotInReviewError, match="no Run Report page in review"):
        FileRunStore(tmp_path / "elsewhere").read_run_report(record)
    _finalise(store, record)
    with pytest.raises(RunNotInReviewError):
        store.read_run_report(record)


# --- Follow-up folders (Story 6.2) ---


def _followup(followup_id: str = "fu-20261129T100000Z") -> FollowupRecord:
    return FollowupRecord.model_validate(
        {
            "followup_id": followup_id,
            "program_id": "PRG-ERP",
            "run_id": "03-20261127T090507Z",
            "week": 3,
            "run_status": "review",
            "question": "Which SKUs block UAT?",
            "asked_at": NOW,
            "folder": f"followups/{followup_id}",
            "status": AgentPartStatus.FAILED,
            "status_text": "Failed",
        }
    )


PARETO = Fact.model_validate(
    {
        "fact_id": "pareto_sku_count.program",
        "value": Decimal(3),
        "unit": FactUnit.COUNT,
        "sources": [{"dataset": "uat_scenarios"}],
    }
)


def test_a_followup_is_written_in_its_own_folder_of_the_run(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    run_folder = store.create_run(_record())
    page = store.write_followup(_record(), _followup(), html="<p>page</p>", facts=(PARETO,))
    folder = run_folder / "followups" / "fu-20261129T100000Z"
    assert page == folder / FOLLOWUP_REPORT_FILE
    assert page.read_text() == "<p>page</p>"
    saved = json.loads((folder / FOLLOWUP_FILE).read_text())
    assert FollowupRecord.model_validate(saved["followup"]) == _followup()
    assert [Fact.model_validate(f) for f in saved["new_facts"]] == [PARETO]
    assert store.followup_folder(_record(), "fu-20261129T100000Z") == folder
    assert sorted(p.name for p in run_folder.iterdir()) == ["followups", "review", "run.json"]


def test_a_followup_folder_is_never_overwritten(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    store.write_followup(_record(), _followup(), html="first", facts=())
    with pytest.raises(RunFolderExistsError, match="fu-20261129T100000Z"):
        store.write_followup(_record(), _followup(), html="second", facts=())
    folder = store.followup_folder(_record(), "fu-20261129T100000Z")
    assert (folder / FOLLOWUP_REPORT_FILE).read_text() == "first"


def test_a_followup_of_a_run_without_a_folder_is_refused(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    with pytest.raises(UnknownRunError, match="03-20261127T090507Z"):
        store.write_followup(_record(), _followup(), html="page", facts=())
    assert not (tmp_path / "runs" / "PRG-ERP" / "03-20261127T090507Z").exists()


@pytest.mark.parametrize("followup_id", ["../x", "fu-1/..", "final"])
def test_a_followup_id_that_is_not_a_followup_id_names_no_folder(
    tmp_path: Path, followup_id: str
) -> None:
    with pytest.raises(ValueError, match="Follow-up ID"):
        FileRunStore(tmp_path / "runs").followup_folder(_record(), followup_id)


# --- SteerCo Pack versions (Story 5.6) ---


def _pack_version(number: int = 1) -> PackVersion:
    return PackVersion.from_draft(sample_draft(), number)


def test_a_pack_version_is_written_as_json_into_review_pack(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    folder = store.create_run(_record())
    version = _pack_version()
    paths = store.write_pack_version(_record(), version)
    expected = folder / "review" / PACK_FOLDER / "steerco-pack-v1.json"
    assert paths == (expected,)
    assert store.pack_version_path(_record(), 1) == expected
    assert PackVersion.model_validate_json(expected.read_text(encoding="utf-8")) == version
    assert store.read_pack_version(_record(), 1) == version


def test_a_pptx_is_written_beside_the_json_when_given(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    paths = store.write_pack_version(_record(), _pack_version(2), RenderedPack(b"deck", "note"))
    assert [p.name for p in paths] == [
        "steerco-pack-v2.json",
        "steerco-pack-v2.pptx",
        "cover-message-v2.txt",
    ]
    assert paths[1].read_bytes() == b"deck"
    assert paths[2].read_text(encoding="utf-8") == "note"


def test_a_pack_version_is_never_overwritten(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    store.write_pack_version(_record(), _pack_version())
    before = store.pack_version_path(_record(), 1).read_bytes()
    with pytest.raises(RunFolderExistsError, match=r"steerco-pack-v1\.json"):
        store.write_pack_version(_record(), _pack_version())
    assert store.pack_version_path(_record(), 1).read_bytes() == before


def test_a_pack_version_needs_the_runs_review_folder(tmp_path: Path) -> None:
    with pytest.raises(RunNotInReviewError, match="review"):
        FileRunStore(tmp_path / "runs").write_pack_version(_record(), _pack_version())


def test_a_missing_pack_version_is_no_pack_draft(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    with pytest.raises(NoPackDraftError, match="version 3"):
        store.read_pack_version(_record(), 3)


def test_a_failed_pptx_leaves_no_json_of_the_version(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    pptx = store.pack_version_path(_record(), 2).with_suffix(".pptx")
    pptx.parent.mkdir()
    pptx.write_bytes(b"orphan")
    with pytest.raises(RunFolderExistsError, match=r"steerco-pack-v2\.pptx"):
        store.write_pack_version(_record(), _pack_version(2), RenderedPack(b"deck", "note"))
    assert not store.pack_version_path(_record(), 2).exists()
    assert pptx.read_bytes() == b"orphan"


@pytest.mark.parametrize("content", [b"\xff\xfe not utf-8", b'{"version": "secret text"}'])
def test_an_unreadable_pack_version_is_a_copilot_error_naming_run_and_version(
    tmp_path: Path, content: bytes
) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    path = store.pack_version_path(_record(), 1)
    path.parent.mkdir()
    path.write_bytes(content)
    with pytest.raises(NoPackDraftError) as caught:
        store.read_pack_version(_record(), 1)
    message = str(caught.value)
    assert "03-20261127T090507Z" in message
    assert "version 1" in message
    assert "secret" not in message


def test_discarding_an_unlogged_version_removes_its_files_only(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    kept = store.write_pack_version(_record(), _pack_version())
    paths = store.write_pack_version(
        _record(),
        _pack_version().next_version(_pack_version().pack, _pack_version().slide_notes),
        RenderedPack(b"deck", "note"),
    )
    store.discard_pack_version(_record(), paths)
    assert not any(path.exists() for path in paths)
    assert all(path.is_file() for path in kept)
    store.discard_pack_version(_record(), paths)  # already gone: nothing to do


def test_discarding_refuses_a_file_outside_the_runs_pack_folder(tmp_path: Path) -> None:
    store = FileRunStore(tmp_path / "runs")
    store.create_run(_record())
    outside = tmp_path / "other.json"
    outside.write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="not a pack version file"):
        store.discard_pack_version(_record(), (outside,))
    assert outside.is_file()
