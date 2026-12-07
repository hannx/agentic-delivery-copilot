"""The final pack's files and open actions, built from the latest version (FR-20, FR-27)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import anyio
import pytest
from sample_pack_draft import ready_version
from sample_pack_edits import demo_record
from sample_steerco_pack import CONTEXT, sample_records, sample_state

from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.steerco_pptx import PptxSteercoRenderer
from delivery_copilot.application.final_pack import FinalPack, build_final_pack
from delivery_copilot.application.pack_review import PackReview
from delivery_copilot.domain.errors import NoPackDraftError
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.pack_review import PackReviewInputs
from delivery_copilot.domain.pack_versions import PackEditEntry, PackEditLog, first_version_entry
from delivery_copilot.domain.runs import PackContext

RECORD = demo_record()
STORED = StoredRun(record=RECORD, previous_run_id=None, signals=(), figures=())


class _State:
    def __init__(self, versions: int = 1) -> None:
        at = datetime(2026, 12, 3, tzinfo=UTC)
        self.log = PackEditLog(
            (first_version_entry(RECORD.program_id, RECORD.run_id, at),) * versions
        )

    def record_pack_edit(self, entry: PackEditEntry) -> None:
        raise NotImplementedError  # pragma: no cover  # finalising edits nothing

    def pack_edit_log(self, program_id: str, run_id: str) -> PackEditLog:
        return self.log

    def number_justifications(
        self, program_id: str, run_id: str
    ) -> tuple[NumberJustification, ...]:
        return ()


def _build(
    tmp_path: Path, state: _State, review: PackReview | None, run: StoredRun = STORED
) -> FinalPack | None:
    store = FileRunStore(tmp_path)
    store.create_run(RECORD)
    store.write_pack_version(RECORD, ready_version())

    async def load(stored: StoredRun) -> PackReview | None:
        return review

    async def build() -> FinalPack | None:
        return await build_final_pack(run, state=state, store=store, review_loader=load)

    return anyio.run(build)


PRE_READ = "PRG-ERP_SteerCo_2026-12-02_pre-read.pptx"


def test_a_ready_pack_gives_five_files_and_its_open_previous_actions(tmp_path: Path) -> None:
    inputs = PackReviewInputs(sample_state(), sample_records(), CONTEXT)
    pack = _build(tmp_path, _State(), PackReview(inputs, PptxSteercoRenderer()))
    assert pack is not None
    assert sorted(pack.files) == [
        PRE_READ,
        "cover-message.txt",
        "edit-log.json",
        "steerco-pack-send-copy.pptx",
        "steerco-pack.pptx",
    ]
    assert pack.files[PRE_READ] == pack.files["steerco-pack-send-copy.pptx"]
    assert [action.description for action in pack.open_actions] == [
        "Sign off the data cleansing rules"
    ]
    log = json.loads(pack.files["edit-log.json"])
    assert (log["versions"], log["edits"], log["entries"][0]["summary"]) == (1, 0, "first draft")


def test_a_run_without_a_pack_has_nothing_to_build(tmp_path: Path) -> None:
    assert _build(tmp_path, _State(versions=0), None) is None


def test_a_pack_without_its_context_cannot_be_checked(tmp_path: Path) -> None:
    with pytest.raises(NoPackDraftError, match="start a new run of week 5"):
        _build(tmp_path, _State(), None)


def test_a_drafted_pack_whose_first_version_was_never_saved_is_refused(tmp_path: Path) -> None:
    context = PackContext(program_name="P", as_of=CONTEXT.as_of, meeting_date=CONTEXT.meeting_date)
    stored = replace(STORED, record=RECORD.model_copy(update={"pack_context": context}))
    with pytest.raises(NoPackDraftError, match="start a new run of week 5"):
        _build(tmp_path, _State(versions=0), None, stored)


def test_the_pre_read_file_is_dated_from_the_runs_meeting_date(tmp_path: Path) -> None:
    context = replace(CONTEXT, meeting_date=date(2027, 1, 15))
    inputs = PackReviewInputs(sample_state(), sample_records(), context)
    pack = _build(tmp_path, _State(), PackReview(inputs, PptxSteercoRenderer()))
    assert pack is not None
    assert "PRG-ERP_SteerCo_2027-01-15_pre-read.pptx" in pack.files
