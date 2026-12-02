"""The Error Log entry: one shape for every failed check (AD-17, FR-45)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType

RECORDED = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def _raw(**overrides: object) -> dict[str, Any]:
    values: dict[str, Any] = {
        "program_id": "PRG-ERP",
        "run_id": "03-20261201T090000Z",
        "error_type": "tool_not_allowed",
        "source_refs": ["INT-402"],
        "found_by": "tool_allow_list",
        "caught_by": "check",
        "detail": "risk_analyst called Bash, which is not on its allow-list",
        "recorded_at": RECORDED,
    }
    values.update(overrides)
    return values


def test_error_types_are_the_ad17_seven_the_guard_types_failed_calls_and_person_checks() -> None:
    assert {error_type.value for error_type in ErrorType} == {
        "wrong_citation",
        "wrong_speaker",
        "unsupported_claim",
        "internal_financial_leak",
        "number_mismatch",
        "injection_suspected",
        "data_defect_missed",
        "tool_not_allowed",
        "write_outside_run_folder",
        "protected_path_access",
        "turn_limit_reached",
        "budget_exhausted",
        "agent_call_failed",
        "person_named",
        "person_evaluated",
    }


def test_caught_by_is_a_check_or_a_person() -> None:
    assert {caught.value for caught in CaughtBy} == {"check", "person"}


def test_a_valid_entry_parses() -> None:
    entry = ErrorLogEntry.model_validate(_raw())
    assert entry.error_type is ErrorType.TOOL_NOT_ALLOWED
    assert entry.caught_by is CaughtBy.CHECK
    assert entry.source_refs == ("INT-402",)
    assert entry.recorded_at == RECORDED


def test_source_refs_default_to_none() -> None:
    raw = _raw()
    del raw["source_refs"]
    assert ErrorLogEntry.model_validate(raw).source_refs == ()


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("run_id", "../escape"),
        ("program_id", ""),
        ("error_type", "typo"),
        ("caught_by", "robot"),
        ("found_by", " "),
        ("detail", ""),
        ("recorded_at", datetime(2026, 12, 1, 9, 0)),  # naive on purpose
        ("source_refs", [" "]),
    ],
)
def test_invalid_fields_are_refused(field: str, value: object) -> None:
    with pytest.raises(ValidationError) as caught:
        ErrorLogEntry.model_validate(_raw(**{field: value}))
    assert {error["loc"][0] for error in caught.value.errors()} == {field}


def test_entries_are_frozen_and_refuse_unknown_fields() -> None:
    entry = ErrorLogEntry.model_validate(_raw())
    with pytest.raises(ValidationError):
        entry.detail = "changed"  # type: ignore[misc]  # proving the model is frozen
    with pytest.raises(ValidationError):
        ErrorLogEntry.model_validate(_raw(tool_input={"path": "/etc"}))


def test_entries_round_trip_through_json() -> None:
    entry = ErrorLogEntry.model_validate(_raw())
    assert ErrorLogEntry.model_validate_json(entry.model_dump_json()) == entry


def test_an_entry_has_no_note_unless_a_person_gave_one() -> None:
    assert ErrorLogEntry.model_validate(_raw()).note is None
    entry = ErrorLogEntry.model_validate(
        _raw(caught_by="person", found_by="Delivery Manager", note="Said by the vendor, not us")
    )
    assert entry.note == "Said by the vendor, not us"
    assert ErrorLogEntry.model_validate_json(entry.model_dump_json()) == entry


@pytest.mark.parametrize("note", ["", "   "])
def test_a_blank_note_is_refused(note: str) -> None:
    with pytest.raises(ValidationError) as caught:
        ErrorLogEntry.model_validate(_raw(note=note))
    assert {error["loc"][0] for error in caught.value.errors()} == {"note"}
