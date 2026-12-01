"""CheckResult: the one result type of every check, and the Error Log entry of a failure.

Every check is a pure domain function returning a :class:`CheckResult` (AD-7). Hooks,
adapters and the application only call checks; a failed result with a run becomes exactly
one :class:`ErrorLogEntry`, caught by check (AD-17).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType


@dataclass(frozen=True)
class CheckResult:
    """The outcome of one check.

    Attributes:
        check: The check's name; becomes the entry's found-by.
        passed: Whether the check passed.
        error_type: What went wrong; set exactly when the check failed.
        detail: Code-written description of the failure; never raw input.
        source_refs: IDs of the source records involved, if any.
    """

    check: str
    passed: bool
    error_type: ErrorType | None = None
    detail: str = ""
    source_refs: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Refuse a nameless check, a failure without type or detail, a pass with a type."""
        if not self.check.strip():
            msg = "a check needs a name"
            raise ValueError(msg)
        if self.passed == (self.error_type is not None):
            msg = "a failed check needs an error type and a passed check has none"
            raise ValueError(msg)
        if not self.passed and not self.detail.strip():
            msg = "a failed check needs a detail"
            raise ValueError(msg)

    @classmethod
    def ok(cls, check: str) -> CheckResult:
        """Return a passed result of ``check``."""
        return cls(check=check, passed=True)

    @classmethod
    def failed(
        cls,
        check: str,
        error_type: ErrorType,
        detail: str,
        source_refs: tuple[str, ...] = (),
    ) -> CheckResult:
        """Return a failed result of ``check``."""
        return cls(
            check=check,
            passed=False,
            error_type=error_type,
            detail=detail,
            source_refs=source_refs,
        )


def error_log_entry(
    result: CheckResult, *, program_id: str, run_id: str, recorded_at: datetime
) -> ErrorLogEntry:
    """Return the Error Log entry of a failed ``result``, caught by check.

    Raises:
        ValueError: If ``result`` passed: a passed check writes no entry.
    """
    if result.passed or result.error_type is None:
        msg = f"check {result.check} passed; only a failed check writes an entry"
        raise ValueError(msg)
    return ErrorLogEntry(
        program_id=program_id,
        run_id=run_id,
        error_type=result.error_type,
        source_refs=result.source_refs,
        found_by=result.check,
        caught_by=CaughtBy.CHECK,
        detail=result.detail,
        recorded_at=recorded_at,
    )
