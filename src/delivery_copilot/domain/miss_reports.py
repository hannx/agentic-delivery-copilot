"""Misses the DM reports: errors a person caught that the checks missed (FR-45, AD-17, SM-C3).

``copilot report-miss`` is validated into one typed command, :class:`ReportMissCommand`
(AD-13), naming the run, the error type, the affected item and the DM's note. A missing or
blank note is refused first with :class:`MissingNoteError`. Only the types a person can see
in an output are reportable: the AD-17 types and the person checks; guard and runtime types
(tools, paths, turns, budget, failed calls) are refused. The affected item must be known to
the run: a record ID of its week, one of its Signal IDs, a Review Item target ID or one of
its fact IDs, those its Follow-up Runs added included. The entry written is caught by a
person and found by the DM's role, never her name; its ``detail`` is written by code and
her note is kept apart in ``note``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from datetime import UTC, datetime
from typing import Final

from pydantic import ValidationError, field_validator

from delivery_contracts.base import ContractModel, SourceId, Text
from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.program_config import SimpleName
from delivery_copilot.domain.errors import (
    InvalidMissReportError,
    MissingNoteError,
    UnknownMissItemError,
)
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.number_checks import record_ids
from delivery_copilot.domain.overrides import DM_ROLE, ReviewItem
from delivery_copilot.domain.runs import WeekSnapshot

REPORTABLE_ERROR_TYPES: Final = (
    ErrorType.WRONG_CITATION,
    ErrorType.WRONG_SPEAKER,
    ErrorType.UNSUPPORTED_CLAIM,
    ErrorType.INTERNAL_FINANCIAL_LEAK,
    ErrorType.NUMBER_MISMATCH,
    ErrorType.INJECTION_SUSPECTED,
    ErrorType.DATA_DEFECT_MISSED,
    ErrorType.PERSON_NAMED,
    ErrorType.PERSON_EVALUATED,
)
"""The error types a person reports: AD-17's seven and the two person checks, in order."""
REPORTABLE_TEXT: Final = ", ".join(error_type.value for error_type in REPORTABLE_ERROR_TYPES)
MISSING_NOTE_TEXT: Final = (
    "a reported miss needs a note: give --note or type one when asked; nothing was recorded"
)
NOT_REPORTABLE_TEXT: Final = (
    f"the error type is not one a person reports; give one of: {REPORTABLE_TEXT}; "
    "nothing was recorded"
)


class ReportMissCommand(ContractModel):
    """The DM's report of an error the checks missed, on one recorded run.

    Attributes:
        run_id: The run the error was found in.
        error_type: What went wrong; one of :data:`REPORTABLE_ERROR_TYPES`.
        item_id: The affected record, Signal, Review Item or fact, by its ID.
        note: The DM's own words on what she found.
    """

    run_id: SimpleName
    error_type: ErrorType
    item_id: SourceId
    note: Text

    @field_validator("error_type")
    @classmethod
    def _reportable(cls, error_type: ErrorType) -> ErrorType:
        """Refuse a guard or runtime type: a person does not report those."""
        if error_type not in REPORTABLE_ERROR_TYPES:
            raise ValueError(NOT_REPORTABLE_TEXT)
        return error_type


def require_note(note: object) -> str:
    """Return ``note`` unchanged if it holds text.

    Raises:
        MissingNoteError: If it is missing, not text or blank.
    """
    if not isinstance(note, str) or not note.strip():
        raise MissingNoteError(MISSING_NOTE_TEXT)
    return note


def _problems(error: ValidationError) -> str:
    """Each failing field and why, never the value given (it may be anything)."""
    return "; ".join(
        f"{'.'.join(str(part) for part in issue['loc']) or 'command'}: {issue['msg']}"
        for issue in error.errors(include_url=False, include_input=False)
    )


def parse_report_miss_command(raw: Mapping[str, object]) -> ReportMissCommand:
    """Validate ``raw`` into one typed :class:`ReportMissCommand`.

    Raises:
        MissingNoteError: If the note is missing or blank (checked first).
        InvalidMissReportError: If the error type is not reportable (the message lists the
            reportable types) or any other field is missing or invalid (the message names it).
    """
    require_note(raw.get("note"))
    reportable = {error_type.value for error_type in REPORTABLE_ERROR_TYPES}
    if raw.get("error_type") not in reportable:
        raise InvalidMissReportError(NOT_REPORTABLE_TEXT)
    try:
        return ReportMissCommand.model_validate(dict(raw))
    except ValidationError as error:
        msg = f"invalid miss report: {_problems(error)}; nothing was recorded"
        raise InvalidMissReportError(msg) from error


def known_items(
    snapshot: WeekSnapshot,
    stored: StoredRun,
    review_items: Iterable[ReviewItem],
    followup_fact_ids: Iterable[str] = (),
) -> frozenset[str]:
    """Return every ID a miss on the run can name.

    That is each record ID of the reloaded week, each Signal ID of the run, each Review Item
    target ID, each fact ID of the run and each fact ID its Follow-up Runs added.
    """
    found = set(record_ids(snapshot, (tracked.signal for tracked in stored.signals)))
    found.update(item.target_id for item in review_items)
    found.update(fact.fact_id for fact in stored.facts)
    found.update(followup_fact_ids)
    return frozenset(found)


def require_known_item(item_id: str, run_id: str, known: frozenset[str]) -> None:
    """Refuse an item the run does not know.

    Raises:
        UnknownMissItemError: If ``item_id`` is not in ``known``.
    """
    if item_id not in known:
        msg = (
            f"{item_id} is not a record, Signal, Review Item or fact of run {run_id}; "
            "nothing was recorded"
        )
        raise UnknownMissItemError(msg)


def missed_error_entry(
    command: ReportMissCommand, program_id: str, recorded_at: datetime
) -> ErrorLogEntry:
    """Return the Error Log entry of a reported miss: caught by a person, found by the DM."""
    detail = (
        f"The {DM_ROLE} reported a {command.error_type.value} on {command.item_id} "
        "that the checks missed"
    )
    return ErrorLogEntry(
        program_id=program_id,
        run_id=command.run_id,
        error_type=command.error_type,
        source_refs=(command.item_id,),
        found_by=DM_ROLE,
        caught_by=CaughtBy.PERSON,
        detail=detail,
        recorded_at=recorded_at.astimezone(UTC),
        note=command.note,
    )
