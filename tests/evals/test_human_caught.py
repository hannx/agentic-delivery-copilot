"""SM-C3: errors people caught that the checks missed, counted by code and by error type."""

from __future__ import annotations

from datetime import UTC, datetime

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from evals.human_caught import (
    HumanCaughtCount,
    HumanCaughtType,
    count_human_caught,
    human_caught_lines,
)

RECORDED = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)


def _entry(error_type: ErrorType, caught_by: CaughtBy = CaughtBy.PERSON) -> ErrorLogEntry:
    return ErrorLogEntry(
        program_id="PRG-ERP",
        run_id="05-20261202T090001Z",
        error_type=error_type,
        found_by="Delivery Manager" if caught_by is CaughtBy.PERSON else "citation_check",
        caught_by=caught_by,
        detail="code-written",
        recorded_at=RECORDED,
    )


def test_only_person_caught_entries_are_counted_by_type_in_reportable_order() -> None:
    entries = (
        _entry(ErrorType.WRONG_SPEAKER),
        _entry(ErrorType.WRONG_CITATION, CaughtBy.CHECK),
        _entry(ErrorType.PERSON_NAMED),
        _entry(ErrorType.WRONG_SPEAKER),
        _entry(ErrorType.WRONG_CITATION),
    )
    assert count_human_caught(entries) == HumanCaughtCount(
        total=4,
        by_type=(
            HumanCaughtType(error_type=ErrorType.WRONG_CITATION, count=1),
            HumanCaughtType(error_type=ErrorType.WRONG_SPEAKER, count=2),
            HumanCaughtType(error_type=ErrorType.PERSON_NAMED, count=1),
        ),
    )


def test_no_entries_count_zero() -> None:
    assert count_human_caught(()) == HumanCaughtCount()
    assert HumanCaughtCount() == HumanCaughtCount(total=0, by_type=())


def test_the_lines_give_the_total_then_each_type() -> None:
    count = count_human_caught((_entry(ErrorType.WRONG_SPEAKER), _entry(ErrorType.PERSON_NAMED)))
    assert human_caught_lines(count) == [
        "Errors caught by people, missed by checks (SM-C3): 2",
        "  wrong_speaker: 1",
        "  person_named: 1",
    ]
    assert human_caught_lines(HumanCaughtCount()) == [
        "Errors caught by people, missed by checks (SM-C3): 0"
    ]
