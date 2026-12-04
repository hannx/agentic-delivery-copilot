"""StatePort over SQLite: ``<runs_root>/<program_id>/state.sqlite3``, append-only (AD-4, AD-14).

One database per Program, in WAL mode, opened for each call and holding each transaction
briefly. Its schema comes from numbered plain-SQL migrations (``state_migrations/NNNN_*.sql``)
applied in order and counted by ``PRAGMA user_version``. It also holds each run's Review Items
and the DM's Overrides (``0003_overrides.sql``) and its Follow-up Runs with the facts they added
(``0004_followups.sql``) and each run's SteerCo Pack action list (``0005_pack_actions.sql``) and
the edit log of its SteerCo Pack versions (``0006_pack_edit_log.sql``, SQL in
:mod:`~delivery_copilot.adapters.state_pack_edit_log`) and the pack numbers the DM justified
(``0007_number_justifications.sql``); the Error Log also holds the misses the DM reports, read
Program-wide by :meth:`SqliteState.person_caught_errors`. Every table has triggers that abort
any UPDATE or DELETE, and this adapter only inserts and selects. Fact values are stored as the
exact text of their ``Decimal``.
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable, Iterator, Sequence
from contextlib import closing, contextmanager
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Final

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry
from delivery_contracts.facts import Fact, FactUnit
from delivery_contracts.program_config import SIMPLE_NAME_PATTERN
from delivery_contracts.signals import Signal
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.adapters.state_number_justifications import (
    insert_justification,
    select_justifications,
)
from delivery_copilot.adapters.state_pack_edit_log import insert_pack_edit, select_pack_edits
from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.domain.history import (
    KeyFigure,
    PreviousWeek,
    RunHistory,
    SignalStatus,
    StoredRun,
    TrackedSignal,
)
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.overrides import Override, ReviewItem
from delivery_copilot.domain.pack_versions import PackEditEntry, PackEditLog
from delivery_copilot.domain.runs import RunRecord

STATE_FILE: Final = "state.sqlite3"
MIGRATIONS_DIR: Final = Path(__file__).parent / "state_migrations"
_MIGRATION_NAME: Final = re.compile(r"^(\d{4})_[a-z0-9_]+\.sql$")
_SIMPLE_NAME: Final = re.compile(SIMPLE_NAME_PATTERN)


def _migrations() -> tuple[tuple[int, str], ...]:
    """Every migration as (number, SQL), in number order."""
    found: list[tuple[int, str]] = []
    for path in sorted(MIGRATIONS_DIR.iterdir()):
        match = _MIGRATION_NAME.fullmatch(path.name)
        if match:
            found.append((int(match.group(1)), path.read_text(encoding="utf-8")))
    return tuple(found)


def _statements(sql: str) -> Iterator[str]:
    """Split a migration into complete SQL statements (a trigger body stays whole)."""
    pending = ""
    for part in sql.split(";"):
        pending += part + ";"
        if sqlite3.complete_statement(pending):
            yield pending
            pending = ""
    if pending.rstrip(";").strip():
        yield pending.rstrip(";")


def _user_version(connection: sqlite3.Connection) -> int:
    (version,) = connection.execute("PRAGMA user_version").fetchone()
    return int(version)


def _migrate(connection: sqlite3.Connection) -> None:
    """Apply the pending migrations in one transaction, re-reading the version under the lock.

    Another process may have migrated the database since the first read, so the version is
    read again after ``BEGIN IMMEDIATE`` and migrations already applied are skipped.
    """
    migrations = _migrations()
    if all(number <= _user_version(connection) for number, _ in migrations):
        return
    connection.execute("BEGIN IMMEDIATE")
    try:
        version = _user_version(connection)
        for number, sql in migrations:
            if number > version:
                for statement in _statements(sql):
                    connection.execute(statement)
                connection.execute(f"PRAGMA user_version = {number}")
        connection.execute("COMMIT")
    except BaseException:
        connection.execute("ROLLBACK")
        raise


class SqliteState:
    """The state of every Program under one runs root."""

    def __init__(self, runs_root: Path) -> None:
        """Keep each Program's state in ``<runs_root>/<program_id>/state.sqlite3``."""
        self.runs_root = runs_root

    def _path(self, program_id: str) -> Path:
        if not _SIMPLE_NAME.fullmatch(program_id):
            msg = f"{program_id!r} is not a simple name"
            raise ValueError(msg)
        root = self.runs_root.resolve()
        path = (root / program_id / STATE_FILE).resolve()
        if not path.is_relative_to(root):  # pragma: no cover  # a simple name stays inside
            msg = f"state of {program_id} resolves outside {root}"
            raise ValueError(msg)
        return path

    @contextmanager
    def _connect(self, program_id: str) -> Iterator[sqlite3.Connection]:
        """Yield a migrated connection to the Program's state, creating it if needed.

        Raises:
            StateError: If the database cannot be opened, migrated or used.
        """
        path = self._path(program_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            with closing(sqlite3.connect(path, isolation_level=None)) as connection:
                connection.execute("PRAGMA journal_mode = WAL")
                connection.execute("PRAGMA foreign_keys = ON")
                _migrate(connection)
                yield connection
        except sqlite3.Error as error:
            msg = f"state of Program {program_id} failed: {error}"
            raise StateError(msg) from error

    @contextmanager
    def _existing(self, program_id: str) -> Iterator[sqlite3.Connection | None]:
        """Yield a connection to the Program's state, or None if it has none (nothing created)."""
        if not self._path(program_id).is_file():
            yield None
            return
        with self._connect(program_id) as connection:
            yield connection

    @staticmethod
    @contextmanager
    def _transaction(connection: sqlite3.Connection) -> Iterator[None]:
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")

    def record_run(self, record: RunRecord, history: RunHistory, facts: Iterable[Fact]) -> None:
        """Insert the run, its Signals with status and all its facts in one transaction.

        Raises:
            StateError: If the run is already recorded or cannot be written.
        """
        previous = None if history.previous is None else history.previous.run_id
        with self._connect(record.program_id) as connection:
            try:
                with self._transaction(connection):
                    connection.execute(
                        "INSERT INTO runs (run_id, program_id, week, previous_run_id, record_json)"
                        " VALUES (?, ?, ?, ?, ?)",
                        (
                            record.run_id,
                            record.program_id,
                            record.week,
                            previous,
                            record.model_dump_json(),
                        ),
                    )
                    connection.executemany(
                        "INSERT INTO run_signals (run_id, position, signal_id, status, signal_json)"
                        " VALUES (?, ?, ?, ?, ?)",
                        [
                            (
                                record.run_id,
                                position,
                                tracked.signal.signal_id,
                                tracked.status.value,
                                tracked.signal.model_dump_json(),
                            )
                            for position, tracked in enumerate(history.signals)
                        ],
                    )
                    connection.executemany(
                        "INSERT INTO run_facts"
                        " (run_id, position, fact_id, value, unit, currency, fact_json)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?)",
                        [
                            (
                                record.run_id,
                                position,
                                fact.fact_id,
                                str(fact.value),
                                fact.unit.value,
                                fact.currency,
                                fact.model_dump_json(),
                            )
                            for position, fact in enumerate(facts)
                        ],
                    )
            except sqlite3.IntegrityError as error:
                msg = f"run {record.run_id} cannot be recorded: {error}"
                raise StateError(msg) from error

    def record_finalisation(self, record: RunRecord, finalised_at: datetime) -> None:
        """Record that the run is final.

        Raises:
            StateError: If the run or its week is already final, or it is not recorded.
        """
        with self._connect(record.program_id) as connection:
            try:
                with self._transaction(connection):
                    connection.execute(
                        "INSERT INTO finalisations (run_id, program_id, week, finalised_at)"
                        " VALUES (?, ?, ?, ?)",
                        (
                            record.run_id,
                            record.program_id,
                            record.week,
                            finalised_at.isoformat(),
                        ),
                    )
            except sqlite3.IntegrityError as error:
                msg = f"run {record.run_id} cannot be recorded as final: {error}"
                raise StateError(msg) from error

    def record_error(self, entry: ErrorLogEntry) -> None:
        """Append ``entry`` to the Program's Error Log.

        Raises:
            StateError: If the entry cannot be written.
        """
        with self._connect(entry.program_id) as connection, self._transaction(connection):
            connection.execute(
                "INSERT INTO error_log"
                " (program_id, run_id, error_type, recorded_at, entry_json)"
                " VALUES (?, ?, ?, ?, ?)",
                (
                    entry.program_id,
                    entry.run_id,
                    entry.error_type.value,
                    entry.recorded_at.isoformat(),
                    entry.model_dump_json(),
                ),
            )

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        """Return the run's entries in the order written; none if the Program has no state."""
        with self._existing(program_id) as connection:
            if connection is None:
                return ()
            rows = connection.execute(
                "SELECT entry_json FROM error_log WHERE program_id = ? AND run_id = ?"
                " ORDER BY entry_id",
                (program_id, run_id),
            )
            return tuple(ErrorLogEntry.model_validate_json(payload) for (payload,) in rows)

    def person_caught_errors(self, program_id: str) -> tuple[ErrorLogEntry, ...]:
        """Return the Program's person-caught entries in order; none if it has no state.

        It writes no entry and creates no state; opening an existing state switches on WAL and
        applies pending migrations, as every other call does.
        """
        with self._existing(program_id) as connection:
            if connection is None:
                return ()
            rows = connection.execute(
                "SELECT entry_json FROM error_log WHERE program_id = ? ORDER BY entry_id",
                (program_id,),
            )
            entries = (ErrorLogEntry.model_validate_json(payload) for (payload,) in rows)
            return tuple(entry for entry in entries if entry.caught_by is CaughtBy.PERSON)

    def record_review_items(self, record: RunRecord, items: Sequence[ReviewItem]) -> None:
        """Insert the run's Review Items in order, in one transaction.

        Raises:
            StateError: If the run is not recorded or already has Review Items.
        """
        with self._connect(record.program_id) as connection:
            try:
                with self._transaction(connection):
                    connection.executemany(
                        "INSERT INTO review_items (run_id, position, kind, target_id, item_json)"
                        " VALUES (?, ?, ?, ?, ?)",
                        [
                            (
                                record.run_id,
                                position,
                                item.kind.value,
                                item.target_id,
                                item.model_dump_json(),
                            )
                            for position, item in enumerate(items)
                        ],
                    )
            except sqlite3.IntegrityError as error:
                msg = f"Review Items of run {record.run_id} cannot be recorded: {error}"
                raise StateError(msg) from error

    def review_items(self, program_id: str, run_id: str) -> tuple[ReviewItem, ...]:
        """Return the run's Review Items in order; none if the Program has no state."""
        with self._existing(program_id) as connection:
            if connection is None:
                return ()
            rows = connection.execute(
                "SELECT i.item_json FROM review_items i JOIN runs r ON r.run_id = i.run_id"
                " WHERE i.run_id = ? AND r.program_id = ? ORDER BY i.position",
                (run_id, program_id),
            )
            return tuple(ReviewItem.model_validate_json(payload) for (payload,) in rows)

    def record_override(self, override: Override) -> None:
        """Append ``override`` to the Program's Overrides.

        Raises:
            StateError: If its run is not recorded or it cannot be written.
        """
        with self._connect(override.program_id) as connection:
            try:
                with self._transaction(connection):
                    connection.execute(
                        "INSERT INTO overrides (program_id, run_id, week, kind, target_id,"
                        " original, value, reason, role, recorded_at, direction, override_json)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            override.program_id,
                            override.run_id,
                            override.week,
                            override.kind.value,
                            override.target_id,
                            override.original,
                            override.value,
                            override.reason,
                            override.role,
                            override.recorded_at.isoformat(),
                            override.direction.value,
                            override.model_dump_json(),
                        ),
                    )
            except sqlite3.IntegrityError as error:
                msg = (
                    f"Override on {override.target_id} of run {override.run_id} "
                    f"cannot be recorded: {error}"
                )
                raise StateError(msg) from error

    def overrides(self, program_id: str, run_id: str) -> tuple[Override, ...]:
        """Return the run's Overrides in the order recorded; none if the Program has no state."""
        with self._existing(program_id) as connection:
            if connection is None:
                return ()
            rows = connection.execute(
                "SELECT override_json FROM overrides WHERE program_id = ? AND run_id = ?"
                " ORDER BY override_id",
                (program_id, run_id),
            )
            return tuple(Override.model_validate_json(payload) for (payload,) in rows)

    def record_number_justification(self, justification: NumberJustification) -> None:
        """Append ``justification`` to the Program's justified numbers.

        Raises:
            StateError: If its run is not recorded or it cannot be written.
        """
        with self._connect(justification.program_id) as connection:
            try:
                with self._transaction(connection):
                    insert_justification(connection, justification)
            except sqlite3.IntegrityError as error:
                msg = f"justification on run {justification.run_id} cannot be recorded: {error}"
                raise StateError(msg) from error

    def number_justifications(
        self, program_id: str, run_id: str
    ) -> tuple[NumberJustification, ...]:
        """Return the run's justified numbers in the order recorded; none without state."""
        with self._existing(program_id) as connection:
            if connection is None:
                return ()
            return select_justifications(connection, program_id, run_id)

    def record_followup(self, followup: FollowupRecord, facts: Sequence[Fact]) -> None:
        """Insert the Follow-up and the facts it added in one transaction.

        Raises:
            StateError: If its run is not recorded, it is already recorded, or one of its
                facts is already a Follow-up fact of the run.
        """
        with self._connect(followup.program_id) as connection:
            try:
                with self._transaction(connection):
                    connection.execute(
                        "INSERT INTO followups (run_id, followup_id, program_id, asked_at,"
                        " run_status, folder, question, status, followup_json)"
                        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            followup.run_id,
                            followup.followup_id,
                            followup.program_id,
                            followup.asked_at.isoformat(),
                            followup.run_status,
                            followup.folder,
                            followup.question,
                            followup.status.value,
                            followup.model_dump_json(),
                        ),
                    )
                    connection.executemany(
                        "INSERT INTO followup_facts (run_id, followup_id, position, fact_id,"
                        " value, unit, currency, fact_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        [
                            (
                                followup.run_id,
                                followup.followup_id,
                                position,
                                fact.fact_id,
                                str(fact.value),
                                fact.unit.value,
                                fact.currency,
                                fact.model_dump_json(),
                            )
                            for position, fact in enumerate(facts)
                        ],
                    )
            except sqlite3.IntegrityError as error:
                msg = (
                    f"Follow-up {followup.followup_id} of run {followup.run_id} "
                    f"cannot be recorded: {error}"
                )
                raise StateError(msg) from error

    def followups(self, program_id: str, run_id: str) -> tuple[FollowupRecord, ...]:
        """Return the run's Follow-ups in the order asked; none if the Program has no state."""
        with self._existing(program_id) as connection:
            if connection is None:
                return ()
            rows = connection.execute(
                "SELECT followup_json FROM followups WHERE program_id = ? AND run_id = ?"
                " ORDER BY rowid",
                (program_id, run_id),
            )
            return tuple(FollowupRecord.model_validate_json(payload) for (payload,) in rows)

    def followup_facts(self, program_id: str, run_id: str) -> tuple[Fact, ...]:
        """Return the facts the run's Follow-ups added, in the order added."""
        with self._existing(program_id) as connection:
            if connection is None:
                return ()
            rows = connection.execute(
                "SELECT f.fact_json FROM followup_facts f JOIN followups u"
                " ON u.run_id = f.run_id AND u.followup_id = f.followup_id"
                " WHERE f.run_id = ? AND u.program_id = ? ORDER BY u.rowid, f.position",
                (run_id, program_id),
            )
            return tuple(Fact.model_validate_json(payload) for (payload,) in rows)

    def record_pack_actions(self, record: RunRecord, actions: Sequence[PreviousAction]) -> None:
        """Insert the action list of the run's pack in order, in one transaction.

        An empty list records nothing, so a later list can still be recorded for the run.

        Raises:
            StateError: If the run is not recorded or its actions are already recorded.
        """
        with self._connect(record.program_id) as connection:
            try:
                with self._transaction(connection):
                    recorded = connection.execute(
                        "SELECT 1 FROM runs WHERE run_id = ? AND program_id = ?",
                        (record.run_id, record.program_id),
                    ).fetchone()
                    if recorded is None:
                        msg = f"pack actions of run {record.run_id} cannot be recorded: no such run"
                        raise StateError(msg)
                    connection.executemany(
                        "INSERT INTO pack_actions (run_id, position, action_json) VALUES (?, ?, ?)",
                        [
                            (record.run_id, position, action.model_dump_json())
                            for position, action in enumerate(actions)
                        ],
                    )
            except sqlite3.IntegrityError as error:
                msg = f"pack actions of run {record.run_id} cannot be recorded: {error}"
                raise StateError(msg) from error

    def last_final_pack_actions(self, program_id: str, week: int) -> tuple[PreviousAction, ...]:
        """Return the action list of the latest final run before ``week``; none if it has none."""
        run_id = self.latest_final_before(program_id, week)
        if run_id is None:
            return ()
        with self._existing(program_id) as connection:
            if connection is None:  # pragma: no cover  # a final run means the state exists
                return ()
            rows = connection.execute(
                "SELECT action_json FROM pack_actions WHERE run_id = ? ORDER BY position",
                (run_id,),
            )
            return tuple(PreviousAction.model_validate_json(payload) for (payload,) in rows)

    def record_pack_edit(self, entry: PackEditEntry) -> None:
        """Append ``entry`` to its run's pack edit log, in one transaction.

        Raises:
            StateError: If the run is not recorded or the version is not the next one.
        """
        with self._connect(entry.program_id) as connection:
            try:
                with self._transaction(connection):
                    insert_pack_edit(connection, entry)
            except sqlite3.IntegrityError as error:  # pragma: no cover  # checked just before
                msg = f"pack version {entry.version} of run {entry.run_id} cannot be logged"
                raise StateError(msg) from error

    def pack_edit_log(self, program_id: str, run_id: str) -> PackEditLog:
        """Return the run's pack edit log; empty if the Program has no state or no version."""
        with self._existing(program_id) as connection:
            if connection is None:
                return PackEditLog(())
            return PackEditLog(select_pack_edits(connection, program_id, run_id))

    @staticmethod
    def _signals(connection: sqlite3.Connection, run_id: str) -> tuple[TrackedSignal, ...]:
        rows = connection.execute(
            "SELECT status, signal_json FROM run_signals WHERE run_id = ? ORDER BY position",
            (run_id,),
        )
        return tuple(
            TrackedSignal(Signal.model_validate_json(payload), SignalStatus(status))
            for status, payload in rows
        )

    @staticmethod
    def _figures(connection: sqlite3.Connection, run_id: str) -> tuple[KeyFigure, ...]:
        rows = connection.execute(
            "SELECT fact_id, value, unit, currency FROM run_facts WHERE run_id = ?"
            " ORDER BY position",
            (run_id,),
        )
        return tuple(
            KeyFigure(fact_id, Decimal(value), FactUnit(unit), currency)
            for fact_id, value, unit, currency in rows
        )

    @staticmethod
    def _facts(connection: sqlite3.Connection, run_id: str) -> tuple[Fact, ...]:
        rows = connection.execute(
            "SELECT fact_json FROM run_facts WHERE run_id = ? ORDER BY position", (run_id,)
        )
        return tuple(Fact.model_validate_json(payload) for (payload,) in rows)

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        """Return the recorded run, or None if the Program has no such run."""
        with self._existing(program_id) as connection:
            if connection is None:
                return None
            row = connection.execute(
                "SELECT r.record_json, r.previous_run_id, f.finalised_at FROM runs r"
                " LEFT JOIN finalisations f ON f.run_id = r.run_id"
                " WHERE r.run_id = ? AND r.program_id = ?",
                (run_id, program_id),
            ).fetchone()
            if row is None:
                return None
            record_json, previous_run_id, finalised_at = row
            return StoredRun(
                record=RunRecord.model_validate_json(record_json),
                previous_run_id=previous_run_id,
                signals=self._signals(connection, run_id),
                figures=self._figures(connection, run_id),
                finalised_at=None if finalised_at is None else datetime.fromisoformat(finalised_at),
                facts=self._facts(connection, run_id),
            )

    def final_run_of_week(self, program_id: str, week: int) -> str | None:
        """Return the ID of the final run of ``week``, or None."""
        with self._existing(program_id) as connection:
            if connection is None:
                return None
            row = connection.execute(
                "SELECT run_id FROM finalisations WHERE program_id = ? AND week = ?",
                (program_id, week),
            ).fetchone()
            return None if row is None else str(row[0])

    def latest_final_before(self, program_id: str, week: int) -> str | None:
        """Return the latest final run before ``week``: highest week, then latest finalised."""
        with self._existing(program_id) as connection:
            if connection is None:
                return None
            row = connection.execute(
                "SELECT run_id FROM finalisations WHERE program_id = ? AND week < ?"
                " ORDER BY week DESC, finalised_at DESC, rowid DESC LIMIT 1",
                (program_id, week),
            ).fetchone()
            return None if row is None else str(row[0])

    def previous_final(self, program_id: str, week: int) -> PreviousWeek | None:
        """Return the previous final week of a run of ``week``, or None."""
        run_id = self.latest_final_before(program_id, week)
        if run_id is None:
            return None
        stored = self.stored_run(program_id, run_id)
        if stored is None:  # pragma: no cover  # a finalisation always names a recorded run
            return None
        return PreviousWeek(
            run_id=run_id,
            week=stored.record.week,
            signals=stored.signals,
            figures=stored.figures,
        )

    def programs_with_run(self, run_id: str) -> tuple[str, ...]:
        """Return every Program under the runs root whose state records ``run_id``, sorted."""
        if not self.runs_root.is_dir():
            return ()
        programs = sorted(
            folder.name
            for folder in self.runs_root.iterdir()
            if (folder / STATE_FILE).is_file() and _SIMPLE_NAME.fullmatch(folder.name)
        )
        return tuple(
            program for program in programs if self.stored_run(program, run_id) is not None
        )
