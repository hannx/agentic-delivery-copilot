"""The Error Log entry: one shape for every failed check and every person-reported error.

Every failed check writes one entry through StatePort, append-only (AD-7, AD-17, FR-45).
Pattern counting (FR-36) groups entries by error type plus shared source refs. An entry
holds only code-written text: never raw tool arguments, paths or source text. The one
exception is ``note``: the text the DM gave when she reported an error the checks missed.
"""

from __future__ import annotations

from enum import StrEnum

from pydantic import AwareDatetime

from delivery_contracts.base import ContractModel, Text
from delivery_contracts.program_config import SimpleName


class ErrorType(StrEnum):
    """What went wrong: AD-17's types, guard types, failed calls and person checks.

    The AD-17 types, the agent guard types (Story 3.2), a failed agent call (Story 3.8) and
    the verification gate's checks that a Claim names or evaluates no person (Story 3.9, G-1).
    """

    WRONG_CITATION = "wrong_citation"
    WRONG_SPEAKER = "wrong_speaker"
    UNSUPPORTED_CLAIM = "unsupported_claim"
    INTERNAL_FINANCIAL_LEAK = "internal_financial_leak"
    NUMBER_MISMATCH = "number_mismatch"
    INJECTION_SUSPECTED = "injection_suspected"
    DATA_DEFECT_MISSED = "data_defect_missed"
    TOOL_NOT_ALLOWED = "tool_not_allowed"
    WRITE_OUTSIDE_RUN_FOLDER = "write_outside_run_folder"
    PROTECTED_PATH_ACCESS = "protected_path_access"
    TURN_LIMIT_REACHED = "turn_limit_reached"
    BUDGET_EXHAUSTED = "budget_exhausted"
    AGENT_CALL_FAILED = "agent_call_failed"
    PERSON_NAMED = "person_named"
    PERSON_EVALUATED = "person_evaluated"


class CaughtBy(StrEnum):
    """Whether a check caught the error or a person reported it."""

    CHECK = "check"
    PERSON = "person"


class ErrorLogEntry(ContractModel):
    """One Error Log entry (AD-17).

    Attributes:
        program_id: The Program of the run.
        run_id: The run in which the error was found.
        error_type: What went wrong, from a fixed list.
        source_refs: IDs of the source records involved, if any.
        found_by: The check name, or the role of the person who reported it.
        caught_by: A check or a person.
        detail: Code-written description; never raw arguments, paths or source text.
        recorded_at: When the entry was written.
        note: The DM's own words on an error she reported; None for a check's entry.
    """

    program_id: SimpleName
    run_id: SimpleName
    error_type: ErrorType
    source_refs: tuple[Text, ...] = ()
    found_by: Text
    caught_by: CaughtBy
    detail: Text
    recorded_at: AwareDatetime
    note: Text | None = None
