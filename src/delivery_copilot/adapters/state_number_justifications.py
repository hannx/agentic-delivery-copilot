"""SQL of the justified pack numbers (Story 5.7, ``0007_number_justifications``).

Kept apart from :mod:`delivery_copilot.adapters.state_sqlite`, which opens the connection and
the transaction and calls these. Only inserts and selects.
"""

from __future__ import annotations

import sqlite3

from delivery_copilot.domain.number_justifications import NumberJustification


def insert_justification(connection: sqlite3.Connection, entry: NumberJustification) -> None:
    """Insert ``entry``; a run that is not recorded breaks the foreign key."""
    connection.execute(
        "INSERT INTO number_justifications (run_id, program_id, location, pack_value,"
        " source_value, reason, role, recorded_at, justification_json)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            entry.run_id,
            entry.program_id,
            entry.location,
            entry.pack_value,
            entry.source_value,
            entry.reason,
            entry.role,
            entry.recorded_at.isoformat(),
            entry.model_dump_json(),
        ),
    )


def select_justifications(
    connection: sqlite3.Connection, program_id: str, run_id: str
) -> tuple[NumberJustification, ...]:
    """Return the run's justified numbers in the order recorded."""
    rows = connection.execute(
        "SELECT justification_json FROM number_justifications"
        " WHERE program_id = ? AND run_id = ? ORDER BY justification_id",
        (program_id, run_id),
    )
    return tuple(NumberJustification.model_validate_json(payload) for (payload,) in rows)
