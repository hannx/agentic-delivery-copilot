"""SQL of the SteerCo Pack edit log in the Program's state (Story 5.6, ``0006_pack_edit_log``).

Kept apart from :mod:`delivery_copilot.adapters.state_sqlite`, which opens the connection and
the transaction and calls these. Only inserts and selects: the table's triggers refuse any
UPDATE or DELETE.
"""

from __future__ import annotations

import json
import sqlite3

from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.pack_versions import PackEditEntry


def insert_pack_edit(connection: sqlite3.Connection, entry: PackEditEntry) -> None:
    """Insert ``entry`` if its run is recorded and its version is the run's next.

    Call inside a transaction, so the check and the insert see the same log.

    Raises:
        StateError: If the run is not recorded or the version is not the next one.
    """
    recorded = connection.execute(
        "SELECT 1 FROM runs WHERE run_id = ? AND program_id = ?",
        (entry.run_id, entry.program_id),
    ).fetchone()
    if recorded is None:
        msg = f"pack version of run {entry.run_id} cannot be logged: no such run"
        raise StateError(msg)
    (latest,) = connection.execute(
        "SELECT COALESCE(MAX(version), 0) FROM pack_edit_log WHERE run_id = ?",
        (entry.run_id,),
    ).fetchone()
    if entry.version != int(latest) + 1:
        msg = (
            f"pack version {entry.version} of run {entry.run_id} cannot be logged: "
            f"the next version is {int(latest) + 1}"
        )
        raise StateError(msg)
    connection.execute(
        "INSERT INTO pack_edit_log (run_id, version, program_id, summary, locations_json,"
        " warnings_json, recorded_at, entry_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            entry.run_id,
            entry.version,
            entry.program_id,
            entry.summary,
            json.dumps(list(entry.locations)),
            json.dumps([kind.value for kind in entry.warnings]),
            entry.recorded_at.isoformat(),
            entry.model_dump_json(),
        ),
    )


def select_pack_edits(
    connection: sqlite3.Connection, program_id: str, run_id: str
) -> tuple[PackEditEntry, ...]:
    """Return the run's edit-log entries in version order."""
    rows = connection.execute(
        "SELECT entry_json FROM pack_edit_log WHERE program_id = ? AND run_id = ? ORDER BY version",
        (program_id, run_id),
    )
    return tuple(PackEditEntry.model_validate_json(payload) for (payload,) in rows)
