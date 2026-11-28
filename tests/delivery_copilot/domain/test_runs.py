"""Run IDs, data gaps, the loaded week and the run record (AD-14, NFR-4, NFR-5)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from delivery_contracts.boundary import validate_records
from delivery_contracts.program import Workstream
from delivery_contracts.source import SourceOperation
from delivery_copilot.domain.errors import (
    CopilotError,
    InvalidRequestError,
    ProgramConfigError,
    RunFolderExistsError,
    SourceUnavailableError,
    UnknownProgramError,
    WeekOutOfRangeError,
)
from delivery_copilot.domain.runs import (
    DatasetLoad,
    GapReason,
    RunRecord,
    SourceGap,
    WeekSnapshot,
    make_run_id,
)

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)


def test_run_id_is_padded_week_and_utc_timestamp() -> None:
    assert make_run_id(3, NOW) == "03-20261127T090507Z"
    assert make_run_id(10, NOW) == "10-20261127T090507Z"


def test_run_id_converts_to_utc() -> None:
    plus_two = NOW.astimezone(timezone(timedelta(hours=2)))
    assert make_run_id(3, plus_two) == "03-20261127T090507Z"


def test_run_id_refuses_naive_time_and_bad_weeks() -> None:
    with pytest.raises(ValueError, match="timezone"):
        make_run_id(3, NOW.replace(tzinfo=None))
    with pytest.raises(ValueError, match="week"):
        make_run_id(0, NOW)


@pytest.mark.parametrize(
    "error",
    [
        ProgramConfigError,
        InvalidRequestError,
        UnknownProgramError,
        WeekOutOfRangeError,
        SourceUnavailableError,
        RunFolderExistsError,
    ],
)
def test_every_run_error_is_a_copilot_error(error: type[Exception]) -> None:
    assert issubclass(error, CopilotError)


def test_gap_reasons_are_fixed_texts() -> None:
    gap = SourceGap(
        operation=SourceOperation.GET_FINANCE,
        datasets=("contract", "rate_card"),
        reason=GapReason.ERROR_REPLY,
    )
    assert gap.model_dump(mode="json") == {
        "operation": "get_finance",
        "datasets": ["contract", "rate_card"],
        "reason": "the source returned an error",
    }
    with pytest.raises(ValidationError):
        SourceGap.model_validate(
            {"operation": "get_finance", "datasets": ["contract"], "reason": "free text"}
        )


def _snapshot() -> WeekSnapshot:
    valid = {"workstream_id": "WS-FIN", "program_id": "PRG-ERP", "name": "Finance"}
    result = validate_records(Workstream, [valid, {"name": 3}], source="workstreams")
    gap = SourceGap(
        operation=SourceOperation.GET_TRANSCRIPTS,
        datasets=("transcripts",),
        reason=GapReason.TIMEOUT,
    )
    return WeekSnapshot(program_id="PRG-ERP", week=3, datasets={"workstreams": result}, gaps=(gap,))


def test_snapshot_counts_valid_and_quarantined_records_per_dataset() -> None:
    snapshot = _snapshot()
    assert snapshot.dataset_loads() == (
        DatasetLoad(name="workstreams", valid_count=1, quarantined_count=1),
    )
    assert snapshot.quarantined_count == 1


def test_run_record_from_snapshot_holds_request_counts_and_gaps() -> None:
    snapshot = _snapshot()
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z", snapshot=snapshot, request="Weekly cut", created_at=NOW
    )
    assert record.status == "review"
    assert record.program_id == "PRG-ERP"
    assert record.week == 3
    assert record.request == "Weekly cut"
    assert record.datasets == snapshot.dataset_loads()
    assert record.gaps == snapshot.gaps
    dumped = record.model_dump(mode="json")
    assert dumped["created_at"] == "2026-11-27T09:05:07Z"
    assert dumped["gaps"][0]["reason"] == "the source did not answer in time"


def test_run_record_refuses_path_shaped_ids() -> None:
    with pytest.raises(ValidationError):
        RunRecord.from_snapshot(run_id="../03", snapshot=_snapshot(), request=None, created_at=NOW)
