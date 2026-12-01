"""CheckResult: the one result type of every check, and its Error Log entry (AD-7, AD-17)."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_copilot.domain.checks import CheckResult, error_log_entry

RECORDED = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


def test_ok_passes_with_no_error_type() -> None:
    result = CheckResult.ok("tool_allow_list")
    assert result.passed
    assert result.check == "tool_allow_list"
    assert result.error_type is None
    assert result.source_refs == ()


def test_failed_carries_type_detail_and_refs() -> None:
    result = CheckResult.failed(
        "write_guard", ErrorType.PROTECTED_PATH_ACCESS, "reaches evals", source_refs=("INT-1",)
    )
    assert not result.passed
    assert result.error_type is ErrorType.PROTECTED_PATH_ACCESS
    assert result.detail == "reaches evals"
    assert result.source_refs == ("INT-1",)


def test_a_failed_result_needs_an_error_type_and_a_passed_one_has_none() -> None:
    with pytest.raises(ValueError, match="error type"):
        CheckResult(check="x", passed=False)
    with pytest.raises(ValueError, match="error type"):
        CheckResult(check="x", passed=True, error_type=ErrorType.TOOL_NOT_ALLOWED)


def test_a_check_needs_a_name_and_a_failure_a_detail() -> None:
    with pytest.raises(ValueError, match="name"):
        CheckResult.ok(" ")
    with pytest.raises(ValueError, match="detail"):
        CheckResult.failed("x", ErrorType.TOOL_NOT_ALLOWED, "")


def test_a_failed_result_becomes_one_entry_caught_by_check() -> None:
    result = CheckResult.failed("spend_cap", ErrorType.BUDGET_EXHAUSTED, "cap reached", ("A",))
    entry = error_log_entry(
        result, program_id="PRG-ERP", run_id="03-20261201T090000Z", recorded_at=RECORDED
    )
    assert entry == ErrorLogEntry(
        program_id="PRG-ERP",
        run_id="03-20261201T090000Z",
        error_type=ErrorType.BUDGET_EXHAUSTED,
        source_refs=("A",),
        found_by="spend_cap",
        caught_by=CaughtBy.CHECK,
        detail="cap reached",
        recorded_at=RECORDED,
    )


def test_a_passed_result_has_no_entry() -> None:
    with pytest.raises(ValueError, match="passed"):
        error_log_entry(
            CheckResult.ok("spend_cap"),
            program_id="PRG-ERP",
            run_id="03-20261201T090000Z",
            recorded_at=RECORDED,
        )
