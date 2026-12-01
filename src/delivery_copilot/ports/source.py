"""SourcePort: the read-only Program source (FR-8, NFR-1, AD-3)."""

from __future__ import annotations

from typing import Protocol

from delivery_contracts.program import Program
from delivery_copilot.domain.runs import WeekSnapshot


class SourcePort(Protocol):
    """Reads Program data; never writes."""

    async def list_programs(self) -> tuple[Program, ...]:
        """Return the Programs the source serves.

        Raises:
            SourceUnavailableError: If the source cannot be reached or gives no valid list.
        """
        ...

    async def load_week(self, program_id: str, week: int) -> WeekSnapshot:
        """Return one Program week, validated at the boundary.

        Invalid records are quarantined and counted; a failing operation or a missing
        dataset becomes a data gap in the snapshot, never an exception (NFR-4, NFR-5).
        Every free-text field of Transcripts and Work Items comes marked as untrusted data
        (``domain/untrusted_text.py``, FR-46).
        """
        ...
