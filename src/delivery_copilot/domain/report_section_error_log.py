"""Run Report section: the Error Log entries written during this run (FR-45, AD-17).

Each row shows the error type, the check or person that found it, whether a check or a
person caught it, the source refs and the code-written detail. Entries hold no raw tool
arguments or source text, so the page shows nothing an agent supplied verbatim.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.error_log import ErrorLogEntry
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

KEY: Final = "error_log"
ORDER: Final = 950
NO_ENTRIES_TEXT: Final = "No check failed in this run."
NO_REFS_TEXT: Final = "-"


@dataclass(frozen=True)
class ErrorLogRow:
    """One Error Log entry as the page shows it."""

    error_type: str
    found_by: str
    caught_by: str
    source_refs: str
    detail: str


def _row(entry: ErrorLogEntry) -> ErrorLogRow:
    return ErrorLogRow(
        error_type=entry.error_type.value,
        found_by=entry.found_by,
        caught_by=entry.caught_by.value,
        source_refs=", ".join(entry.source_refs) or NO_REFS_TEXT,
        detail=entry.detail,
    )


def _build(inputs: ReportInputs) -> SectionData:
    run_id = inputs.record.run_id
    rows = tuple(_row(entry) for entry in inputs.error_log if entry.run_id == run_id)
    return {"rows": rows, "empty_text": NO_ENTRIES_TEXT}


SECTION: Final = SectionSpec(
    key=KEY,
    title="Error Log",
    order=ORDER,
    datasets=(),
    build=_build,
)
"""The Error Log section, discovered by its module name."""
