"""SM-C3: how many errors people caught that the checks missed, by error type (FR-45, AD-17).

The eval's own runs use fresh state where no person reports anything (AD-4), so this count
comes from the DM's real Error Log: the person-caught entries of the Program, read
(never written) through a collaborator the CLI wires in. Every count is computed here, by code.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from typing import Annotated, Final

from pydantic import Field

from delivery_contracts.base import ContractModel
from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType

HUMAN_CAUGHT_LABEL: Final = "Errors caught by people, missed by checks (SM-C3)"


class HumanCaughtType(ContractModel):
    """How many person-caught entries have one error type."""

    error_type: ErrorType
    count: Annotated[int, Field(ge=1)]


class HumanCaughtCount(ContractModel):
    """The Program's person-caught Error Log entries: the total and each error type's count."""

    total: Annotated[int, Field(ge=0)] = 0
    by_type: tuple[HumanCaughtType, ...] = ()
    """Each error type with at least one entry, in the order of :class:`ErrorType`."""


def count_human_caught(entries: Iterable[ErrorLogEntry]) -> HumanCaughtCount:
    """Count the entries caught by a person, in total and by error type; checks' are left out."""
    counts = Counter(entry.error_type for entry in entries if entry.caught_by is CaughtBy.PERSON)
    return HumanCaughtCount(
        total=sum(counts.values()),
        by_type=tuple(
            HumanCaughtType(error_type=error_type, count=counts[error_type])
            for error_type in ErrorType
            if counts[error_type]
        ),
    )


def human_caught_lines(count: HumanCaughtCount) -> list[str]:
    """Return the console lines of ``count``: the total, then one indented line per type."""
    lines = [f"{HUMAN_CAUGHT_LABEL}: {count.total}"]
    lines += [f"  {item.error_type.value}: {item.count}" for item in count.by_type]
    return lines
