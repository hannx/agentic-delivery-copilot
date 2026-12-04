"""The SQLite state: one append-only database per Program under the runs root (AD-4, AD-14)."""

from __future__ import annotations

import inspect
import sqlite3
from contextlib import closing
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.facts import Fact, FactUnit, SourceReference
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.adapters import state_sqlite
from delivery_copilot.adapters.state_sqlite import STATE_FILE, SqliteState
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.errors import StateError
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.domain.history import (
    KeyFigure,
    PreviousWeek,
    RunHistory,
    SignalStatus,
    TrackedSignal,
)
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.override_commands import FalsePositiveOverride, OverrideKind
from delivery_copilot.domain.overrides import Override, ReviewItem, make_override
from delivery_copilot.domain.pack_versions import (
    EditWarningKind,
    PackEditEntry,
    PackEditLog,
    first_version_entry,
)
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.state import (
    FollowupStatePort,
    PackActionsStatePort,
    PackEditLogPort,
    PackEditStatePort,
    StatePort,
)

CREATED = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
FINALISED = datetime(2026, 11, 28, 17, 0, tzinfo=UTC)
TABLES = (
    "error_log",
    "finalisations",
    "followup_facts",
    "followups",
    "number_justifications",
    "overrides",
    "pack_actions",
    "pack_edit_log",
    "review_items",
    "run_facts",
    "run_signals",
    "runs",
)
RECORDED = datetime(2026, 11, 27, 9, 6, tzinfo=UTC)
ACTIONS = (
    PreviousAction(description="Confirm the cutover weekend", due_date=date(2026, 11, 20)),
    PreviousAction(
        description="Sign off the cleansing rules",
        owner="Programme sponsor",
        due_date=date(2026, 11, 25),
        done=True,
    ),
)


def _record(week: int = 3, stamp: str = "20261127T090507Z", program: str = "PRG-ERP") -> RunRecord:
    return RunRecord(
        run_id=f"{week:02d}-{stamp}",
        program_id=program,
        week=week,
        request=None,
        created_at=CREATED,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


def _signal(signal_id: str, week: int, item: str = "WI-1") -> Signal:
    return Signal(
        signal_id=signal_id,
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=(item,)),
        citations=(WorkItemCitation(work_item_id=item),),
        week=week,
        level=RiskLevel.LOW,
        description="Duplicate Work Items",
    )


def _fact(identifier: str, value: str, unit: FactUnit = FactUnit.MONEY) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": Decimal(value),
            "unit": unit,
            "currency": "EUR" if unit is FactUnit.MONEY else None,
            "sources": (SourceReference(dataset="contract"),),
        }
    )


FACTS = (
    _fact("margin_vs_plan.program", "-182234.7049"),
    _fact("cpi.program", "0.9", FactUnit.RATIO),
)


def _history(previous: PreviousWeek | None = None) -> RunHistory:
    return RunHistory(
        previous=previous,
        signals=(
            TrackedSignal(_signal("SIG-003-001", 3), SignalStatus.NEW),
            TrackedSignal(_signal("SIG-002-001", 2, "WI-2"), SignalStatus.CLOSED),
        ),
    )


def _entry(
    run_id: str = "03-20261127T090507Z",
    error_type: ErrorType = ErrorType.TOOL_NOT_ALLOWED,
    program: str = "PRG-ERP",
) -> ErrorLogEntry:
    return ErrorLogEntry(
        program_id=program,
        run_id=run_id,
        error_type=error_type,
        source_refs=("INT-402",),
        found_by="tool_allow_list",
        caught_by=CaughtBy.CHECK,
        detail="risk_analyst called Bash, which is not on its allow-list",
        recorded_at=RECORDED,
    )


ITEMS = (
    ReviewItem(
        kind=OverrideKind.SIGNAL,
        target_id="SIG-003-001",
        label="Duplicate Work Items",
        original="Raised (Low)",
        anchors=SignalAnchors(work_item_ids=("WI-1",)),
    ),
    ReviewItem(
        kind=OverrideKind.RAG_STATUS,
        target_id="WS-FIN",
        label="Workstream WS-FIN",
        original="Green",
        rag_rank=0,
    ),
)


def _override(record: RunRecord, minutes: int = 0, reason: str = "Known duplicate") -> Override:
    return make_override(
        FalsePositiveOverride(
            kind="signal", run_id=record.run_id, target_id="SIG-003-001", reason=reason
        ),
        ITEMS[0],
        program_id=record.program_id,
        week=record.week,
        recorded_at=RECORDED.replace(minute=minutes),
    )


def _state(tmp_path: Path) -> SqliteState:
    return SqliteState(tmp_path / "runs")


def _connect(tmp_path: Path, program: str = "PRG-ERP") -> sqlite3.Connection:
    return sqlite3.connect(tmp_path / "runs" / program / STATE_FILE)


def test_a_completed_run_is_stored_with_its_signals_and_exact_facts(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    stored = state.stored_run("PRG-ERP", record.run_id)
    assert stored is not None
    assert stored.record == record
    assert stored.status == "review"
    assert stored.finalised_at is None
    assert stored.previous_run_id is None
    assert stored.signals == _history().signals
    assert stored.figures == (
        KeyFigure("margin_vs_plan.program", Decimal("-182234.7049"), FactUnit.MONEY, "EUR"),
        KeyFigure("cpi.program", Decimal("0.9"), FactUnit.RATIO, None),
    )
    assert stored.facts == FACTS


def test_the_database_is_one_per_program_in_wal_mode_with_its_migrations(tmp_path: Path) -> None:
    _state(tmp_path).record_run(_record(), _history(), FACTS)
    with closing(_connect(tmp_path)) as connection:
        assert connection.execute("PRAGMA journal_mode").fetchone() == ("wal",)
        assert connection.execute("PRAGMA user_version").fetchone() == (7,)
        names = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        assert tuple(sorted(name for (name,) in names)) == TABLES


def test_reopening_applies_no_migration_twice(tmp_path: Path) -> None:
    _state(tmp_path).record_run(_record(), _history(), FACTS)
    _state(tmp_path).record_run(_record(stamp="20261127T100000Z"), _history(), FACTS)
    with closing(_connect(tmp_path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (7,)


def _filled(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    state.record_review_items(record, ITEMS)
    state.record_override(_override(record))
    state.record_finalisation(record, FINALISED)
    state.record_error(_entry())
    state.record_followup(_followup(record), (PARETO,))
    state.record_pack_actions(record, ACTIONS)
    state.record_pack_edit(first_version_entry("PRG-ERP", record.run_id, RECORDED))
    state.record_number_justification(_justification(record, "EUR 5"))


def _justification(record: RunRecord, value: str) -> NumberJustification:
    return NumberJustification(
        program_id=record.program_id,
        run_id=record.run_id,
        location="budget.title",
        pack_value=value,
        source_value=None,
        reason="Agreed in the meeting",
        recorded_at=RECORDED,
    )


def test_justified_numbers_are_kept_in_order_and_need_a_recorded_run(tmp_path: Path) -> None:
    state, record = _state(tmp_path), _record()
    assert state.number_justifications("PRG-ERP", record.run_id) == ()
    entries = (_justification(record, "EUR 5"), _justification(record, "EUR 6"))
    with pytest.raises(StateError, match="cannot be recorded"):
        state.record_number_justification(entries[0])
    state.record_run(record, _history(), FACTS)
    for entry in entries:
        state.record_number_justification(entry)
    assert state.number_justifications("PRG-ERP", record.run_id) == entries


@pytest.mark.parametrize("table", TABLES)
def test_update_on_any_state_table_is_aborted(tmp_path: Path, table: str) -> None:
    _filled(tmp_path)
    with closing(_connect(tmp_path)) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(f"UPDATE {table} SET run_id = run_id")  # noqa: S608  # fixed table names


@pytest.mark.parametrize("table", TABLES)
def test_delete_on_any_state_table_is_aborted(tmp_path: Path, table: str) -> None:
    _filled(tmp_path)
    with closing(_connect(tmp_path)) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(f"DELETE FROM {table}")  # noqa: S608  # fixed table names


@pytest.mark.parametrize(
    "owner",
    [
        StatePort,
        FollowupStatePort,
        PackActionsStatePort,
        PackEditLogPort,
        PackEditStatePort,
        SqliteState,
    ],
)
def test_the_state_offers_no_update_or_delete(owner: type) -> None:
    methods = [name for name, _ in inspect.getmembers(owner, inspect.isfunction)]
    public = [name for name in methods if not name.startswith("_")]
    assert public
    for word in ("update", "delete", "remove", "replace", "set", "change", "drop"):
        assert not [name for name in public if word in name]


def test_a_run_is_recorded_once(tmp_path: Path) -> None:
    state = _state(tmp_path)
    state.record_run(_record(), _history(), FACTS)
    with pytest.raises(StateError, match="03-20261127T090507Z"):
        state.record_run(_record(), _history(), FACTS)


def test_a_failed_recording_leaves_nothing_behind(tmp_path: Path) -> None:
    state = _state(tmp_path)
    duplicate = RunHistory(
        signals=(
            TrackedSignal(_signal("SIG-003-001", 3), SignalStatus.NEW),
            TrackedSignal(_signal("SIG-003-001", 3), SignalStatus.NEW),
        )
    )
    with pytest.raises(StateError):
        state.record_run(_record(), duplicate, FACTS)
    assert state.stored_run("PRG-ERP", _record().run_id) is None


def test_queries_on_a_program_without_state_create_nothing(tmp_path: Path) -> None:
    state = _state(tmp_path)
    assert state.previous_final("PRG-ERP", 4) is None
    assert state.stored_run("PRG-ERP", "03-20261127T090507Z") is None
    assert state.final_run_of_week("PRG-ERP", 3) is None
    assert state.latest_final_before("PRG-ERP", 4) is None
    assert not (tmp_path / "runs").exists()


def test_a_finalised_run_is_final_and_its_week_has_a_final_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    assert state.final_run_of_week("PRG-ERP", 3) is None
    state.record_finalisation(record, FINALISED)
    stored = state.stored_run("PRG-ERP", record.run_id)
    assert stored is not None
    assert stored.status == "final"
    assert stored.finalised_at == FINALISED
    assert state.final_run_of_week("PRG-ERP", 3) == record.run_id


def test_a_second_final_run_of_a_week_is_refused(tmp_path: Path) -> None:
    state = _state(tmp_path)
    first, second = _record(), _record(stamp="20261127T100000Z")
    for record in (first, second):
        state.record_run(record, _history(), FACTS)
    state.record_finalisation(first, FINALISED)
    with pytest.raises(StateError):
        state.record_finalisation(second, FINALISED)
    with pytest.raises(StateError):
        state.record_finalisation(first, FINALISED)


def test_previous_final_is_the_latest_final_week_before_the_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    week_2, week_3, week_4 = _record(2), _record(3), _record(4)
    for record in (week_2, week_3, week_4):
        state.record_run(record, _history(), FACTS)
    assert state.previous_final("PRG-ERP", 4) is None  # nothing final yet
    state.record_finalisation(week_3, FINALISED)
    state.record_finalisation(week_2, FINALISED)
    state.record_finalisation(week_4, FINALISED)
    previous = state.previous_final("PRG-ERP", 4)
    assert previous is not None
    assert (previous.run_id, previous.week) == (week_3.run_id, 3)
    assert previous.signals == _history().signals
    assert [figure.fact_id for figure in previous.figures] == [fact.fact_id for fact in FACTS]
    assert state.latest_final_before("PRG-ERP", 4) == week_3.run_id
    assert state.latest_final_before("PRG-ERP", 3) == week_2.run_id
    assert state.latest_final_before("PRG-ERP", 2) is None
    assert state.latest_final_before("PRG-ERP", 9) == week_4.run_id


def test_the_comparison_is_stored_with_the_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    week_3 = _record(3)
    state.record_run(week_3, _history(), FACTS)
    state.record_finalisation(week_3, FINALISED)
    previous = state.previous_final("PRG-ERP", 4)
    week_4 = _record(4)
    state.record_run(week_4, _history(previous), FACTS)
    stored = state.stored_run("PRG-ERP", week_4.run_id)
    assert stored is not None
    assert stored.previous_run_id == week_3.run_id


def test_programs_are_kept_apart_and_a_run_is_found_by_id(tmp_path: Path) -> None:
    state = _state(tmp_path)
    erp = _record(program="PRG-ERP")
    other = _record(program="PRG-OTHER", stamp="20261127T100000Z")
    state.record_run(erp, _history(), FACTS)
    state.record_run(other, _history(), FACTS)
    assert state.stored_run("PRG-OTHER", erp.run_id) is None
    assert state.programs_with_run(erp.run_id) == ("PRG-ERP",)
    assert state.programs_with_run(other.run_id) == ("PRG-OTHER",)
    assert state.programs_with_run("09-20261127T090507Z") == ()


def test_programs_with_run_on_a_missing_root_is_empty(tmp_path: Path) -> None:
    assert _state(tmp_path).programs_with_run("03-20261127T090507Z") == ()


@pytest.mark.parametrize("program_id", ["../x", "a/b", ""])
def test_a_program_id_that_is_not_a_simple_name_is_refused(tmp_path: Path, program_id: str) -> None:
    with pytest.raises(ValueError, match="simple name"):
        _state(tmp_path).stored_run(program_id, "03-20261127T090507Z")


def test_a_broken_database_is_a_state_error(tmp_path: Path) -> None:
    folder = tmp_path / "runs" / "PRG-ERP"
    folder.mkdir(parents=True)
    (folder / STATE_FILE).write_bytes(b"not a database at all" * 100)
    with pytest.raises(StateError, match="PRG-ERP"):
        _state(tmp_path).stored_run("PRG-ERP", "03-20261127T090507Z")


def test_a_failing_migration_is_rolled_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrations = tmp_path / "migrations"
    migrations.mkdir()
    (migrations / "0001_broken.sql").write_text("CREATE TABLE a (x);\nNOT SQL;\n")
    (migrations / "README.txt").write_text("not a migration")
    monkeypatch.setattr(state_sqlite, "MIGRATIONS_DIR", migrations)
    with pytest.raises(StateError, match="PRG-ERP"):
        _state(tmp_path).record_run(_record(), _history(), FACTS)
    with closing(_connect(tmp_path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (0,)
        assert connection.execute("SELECT name FROM sqlite_master").fetchall() == []


def test_a_migration_applied_by_another_process_meanwhile_is_skipped(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = _state(tmp_path)
    state.record_run(_record(), _history(), FACTS)  # the other process migrated the database
    reads: list[int] = []
    real = state_sqlite._user_version

    def stale_first(connection: sqlite3.Connection) -> int:
        reads.append(1)
        return 0 if len(reads) == 1 else real(connection)  # read before the lock is stale

    monkeypatch.setattr(state_sqlite, "_user_version", stale_first)
    stored = state.stored_run("PRG-ERP", _record().run_id)
    assert stored is not None
    assert len(reads) == 2
    with closing(_connect(tmp_path)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (7,)


# --- Error Log (Story 3.2) ---


def test_error_log_entries_round_trip_in_order_before_the_run_is_recorded(
    tmp_path: Path,
) -> None:
    state = _state(tmp_path)
    first = _entry()
    second = _entry(error_type=ErrorType.BUDGET_EXHAUSTED)
    state.record_error(first)
    state.record_error(second)
    assert state.error_log("PRG-ERP", first.run_id) == (first, second)


def test_error_log_is_filtered_by_run_and_program(tmp_path: Path) -> None:
    state = _state(tmp_path)
    mine = _entry()
    state.record_error(mine)
    state.record_error(_entry(run_id="02-20261120T090507Z"))
    state.record_error(_entry(program="PRG-OTHER"))
    assert state.error_log("PRG-ERP", mine.run_id) == (mine,)
    assert state.error_log("PRG-OTHER", mine.run_id) == (_entry(program="PRG-OTHER"),)


def test_error_log_of_a_program_without_state_is_empty_and_creates_nothing(
    tmp_path: Path,
) -> None:
    assert _state(tmp_path).error_log("PRG-ERP", "03-20261127T090507Z") == ()
    assert not (tmp_path / "runs").exists()


def test_the_same_entry_can_be_logged_twice(tmp_path: Path) -> None:
    state = _state(tmp_path)
    state.record_error(_entry())
    state.record_error(_entry())
    assert len(state.error_log("PRG-ERP", _entry().run_id)) == 2


def test_a_story_2_9_database_gains_the_error_log_and_keeps_its_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    first_only = tmp_path / "migrations"
    first_only.mkdir()
    initial = state_sqlite.MIGRATIONS_DIR / "0001_initial.sql"
    (first_only / initial.name).write_text(initial.read_text())
    monkeypatch.setattr(state_sqlite, "MIGRATIONS_DIR", first_only)
    _state(tmp_path).record_run(_record(), _history(), FACTS)
    monkeypatch.undo()
    state = _state(tmp_path)
    state.record_error(_entry())
    assert state.error_log("PRG-ERP", _entry().run_id) == (_entry(),)
    assert state.stored_run("PRG-ERP", _record().run_id) is not None


def test_review_items_and_overrides_round_trip_in_order(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    state.record_review_items(record, ITEMS)
    later, earlier = _override(record, 30, "Second look"), _override(record, 10)
    state.record_override(later)
    state.record_override(earlier)
    assert state.review_items("PRG-ERP", record.run_id) == ITEMS
    assert state.overrides("PRG-ERP", record.run_id) == (later, earlier)
    other = _record(stamp="20261127T100000Z")
    assert state.review_items("PRG-ERP", other.run_id) == ()
    assert state.overrides("PRG-ERP", other.run_id) == ()


def test_review_items_and_overrides_of_a_program_without_state_are_empty(
    tmp_path: Path,
) -> None:
    state = _state(tmp_path)
    assert state.review_items("PRG-ERP", "03-20261127T090507Z") == ()
    assert state.overrides("PRG-ERP", "03-20261127T090507Z") == ()
    assert not (tmp_path / "runs").exists()


def test_an_override_needs_a_recorded_run_and_a_reason(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    with pytest.raises(StateError, match="cannot be recorded"):
        state.record_override(_override(record))
    state.record_run(record, _history(), FACTS)
    with closing(_connect(tmp_path)) as connection, pytest.raises(sqlite3.IntegrityError):
        connection.execute(
            "INSERT INTO overrides (program_id, run_id, week, kind, target_id, original, value,"
            " reason, role, recorded_at, direction, override_json)"
            " VALUES ('PRG-ERP', ?, 3, 'signal', 'SIG-003-001', 'Raised', 'False positive',"
            " '  ', 'Delivery Manager', '2026-11-27T09:06:00+00:00', 'softening', '{}')",
            (record.run_id,),
        )


def test_review_items_are_recorded_once_per_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    state.record_review_items(record, ITEMS)
    with pytest.raises(StateError, match="Review Items"):
        state.record_review_items(record, ITEMS)
    assert state.review_items("PRG-ERP", record.run_id) == ITEMS


def test_a_story_3_2_database_gains_the_override_tables_and_keeps_its_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    older = tmp_path / "migrations"
    older.mkdir()
    for name in ("0001_initial.sql", "0002_error_log.sql"):
        (older / name).write_text((state_sqlite.MIGRATIONS_DIR / name).read_text())
    monkeypatch.setattr(state_sqlite, "MIGRATIONS_DIR", older)
    _state(tmp_path).record_run(_record(), _history(), FACTS)
    monkeypatch.undo()
    state = _state(tmp_path)
    assert state.review_items("PRG-ERP", _record().run_id) == ()
    state.record_override(_override(_record()))
    assert len(state.overrides("PRG-ERP", _record().run_id)) == 1


# --- Follow-up Runs (Story 6.2) ---

PARETO = _fact("pareto_sku_count.program", "3", FactUnit.COUNT)
SHARE = _fact("pareto_sku_share.program", "0.25", FactUnit.PERCENT)
ASKED = datetime(2026, 11, 29, 10, 0, tzinfo=UTC)


def _followup(record: RunRecord, minute: int = 0, run_status: str = "review") -> FollowupRecord:
    followup_id = f"fu-20261129T10{minute:02d}00Z"
    return FollowupRecord.model_validate(
        {
            "followup_id": followup_id,
            "program_id": record.program_id,
            "run_id": record.run_id,
            "week": record.week,
            "run_status": run_status,
            "question": "Which SKUs block UAT?",
            "asked_at": ASKED.replace(minute=minute),
            "folder": f"followups/{followup_id}",
            "status": AgentPartStatus.COMPLETED,
            "status_text": "Completed",
            "answer": FollowupAnswer.model_validate(
                {
                    "claims": [
                        {
                            "text": "[[fact:pareto_sku_count.program]] SKUs block most",
                            "basis": "fact",
                            "citations": [{"kind": "fact", "fact_id": PARETO.fact_id}],
                        }
                    ]
                }
            ),
            "new_fact_ids": [PARETO.fact_id],
        }
    )


def test_followups_and_their_facts_round_trip_in_order(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    first, second = _followup(record), _followup(record, minute=5, run_status="final")
    state.record_followup(first, (PARETO,))
    state.record_followup(second, (SHARE,))
    assert state.followups("PRG-ERP", record.run_id) == (first, second)
    assert state.followup_facts("PRG-ERP", record.run_id) == (PARETO, SHARE)
    assert state.followups("PRG-ERP", "04-20261127T090507Z") == ()
    assert state.stored_run("PRG-ERP", record.run_id) is not None  # the run is unchanged
    assert state.stored_run("PRG-ERP", record.run_id).facts == FACTS  # type: ignore[union-attr]  # checked just above


def test_followups_of_a_program_without_state_are_empty_and_create_nothing(
    tmp_path: Path,
) -> None:
    state = _state(tmp_path)
    assert state.followups("PRG-ERP", "03-20261127T090507Z") == ()
    assert state.followup_facts("PRG-ERP", "03-20261127T090507Z") == ()
    assert not (tmp_path / "runs").exists()


def test_a_followup_needs_a_recorded_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    state.record_run(_record(), _history(), FACTS)
    with pytest.raises(StateError, match="Follow-up"):
        state.record_followup(_followup(_record(week=4)), ())
    assert state.followups("PRG-ERP", _record(week=4).run_id) == ()


def test_a_followup_is_recorded_once_and_a_fact_once_per_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    state.record_followup(_followup(record), (PARETO,))
    with pytest.raises(StateError, match="Follow-up"):
        state.record_followup(_followup(record), ())
    with pytest.raises(StateError, match="Follow-up"):
        state.record_followup(_followup(record, minute=9), (PARETO,))
    assert len(state.followups("PRG-ERP", record.run_id)) == 1


def test_a_story_5_1_database_gains_the_followup_tables_and_keeps_its_runs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    older = tmp_path / "migrations"
    older.mkdir()
    for name in ("0001_initial.sql", "0002_error_log.sql", "0003_overrides.sql"):
        (older / name).write_text((state_sqlite.MIGRATIONS_DIR / name).read_text())
    monkeypatch.setattr(state_sqlite, "MIGRATIONS_DIR", older)
    _state(tmp_path).record_run(_record(), _history(), FACTS)
    monkeypatch.undo()
    state = _state(tmp_path)
    assert state.followups("PRG-ERP", _record().run_id) == ()
    state.record_followup(_followup(_record()), (PARETO,))
    assert state.followup_facts("PRG-ERP", _record().run_id) == (PARETO,)


@pytest.mark.parametrize("table", ["followups", "followup_facts"])
def test_followups_and_their_facts_refuse_update_and_delete(tmp_path: Path, table: str) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    state.record_followup(_followup(record), (PARETO,))
    with closing(_connect(tmp_path)) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(f"UPDATE {table} SET run_id = run_id")  # noqa: S608  # fixed names
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute(f"DELETE FROM {table}")  # noqa: S608  # fixed names
    assert state.followups("PRG-ERP", record.run_id) == (_followup(record),)
    assert state.followup_facts("PRG-ERP", record.run_id) == (PARETO,)


# --- Misses reported by the DM (Story 5.8) ---


def _person_entry(
    run_id: str = "03-20261127T090507Z",
    error_type: ErrorType = ErrorType.WRONG_SPEAKER,
    program: str = "PRG-ERP",
) -> ErrorLogEntry:
    return ErrorLogEntry(
        program_id=program,
        run_id=run_id,
        error_type=error_type,
        source_refs=("TR-03-1-U02",),
        found_by="Delivery Manager",
        caught_by=CaughtBy.PERSON,
        detail="The Delivery Manager reported a wrong_speaker on TR-03-1-U02",
        recorded_at=RECORDED,
        note="The vendor said it",
    )


def test_person_caught_errors_are_every_run_s_person_entries_in_order(tmp_path: Path) -> None:
    state = _state(tmp_path)
    first = _person_entry()
    second = _person_entry(run_id="02-20261120T090507Z", error_type=ErrorType.PERSON_NAMED)
    state.record_error(_entry())
    state.record_error(first)
    state.record_error(_entry(run_id="02-20261120T090507Z"))
    state.record_error(second)
    state.record_error(_person_entry(program="PRG-OTHER"))
    assert state.person_caught_errors("PRG-ERP") == (first, second)
    assert state.error_log("PRG-ERP", first.run_id) == (_entry(), first)


def test_person_caught_errors_of_a_program_without_state_are_none_and_create_nothing(
    tmp_path: Path,
) -> None:
    assert _state(tmp_path).person_caught_errors("PRG-ERP") == ()
    assert not (tmp_path / "runs").exists()


def test_a_person_caught_entry_refuses_update_and_delete(tmp_path: Path) -> None:
    state = _state(tmp_path)
    state.record_error(_person_entry())
    with closing(_connect(tmp_path)) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE error_log SET entry_json = '{}'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM error_log")
    assert state.person_caught_errors("PRG-ERP") == (_person_entry(),)


# --- SteerCo Pack actions (Story 5.3) ---


def test_pack_actions_of_the_last_final_run_before_the_week_are_read_in_order(
    tmp_path: Path,
) -> None:
    state = _state(tmp_path)
    week_3, week_4 = _record(3), _record(4)
    for record in (week_3, week_4):
        state.record_run(record, _history(), FACTS)
    state.record_pack_actions(week_3, ACTIONS)
    state.record_pack_actions(week_4, ACTIONS[:1])
    assert state.last_final_pack_actions("PRG-ERP", 5) == ()  # nothing final yet
    state.record_finalisation(week_3, FINALISED)
    assert state.last_final_pack_actions("PRG-ERP", 5) == ACTIONS
    assert state.last_final_pack_actions("PRG-ERP", 3) == ()
    state.record_finalisation(week_4, FINALISED)
    assert state.last_final_pack_actions("PRG-ERP", 5) == ACTIONS[:1]


def test_a_final_run_without_pack_actions_has_none(tmp_path: Path) -> None:
    state = _state(tmp_path)
    state.record_run(_record(), _history(), FACTS)
    state.record_finalisation(_record(), FINALISED)
    assert state.last_final_pack_actions("PRG-ERP", 4) == ()


def test_pack_actions_of_a_program_without_state_are_none(tmp_path: Path) -> None:
    assert _state(tmp_path).last_final_pack_actions("PRG-ERP", 4) == ()
    assert not (tmp_path / "runs" / "PRG-ERP").exists()


def test_pack_actions_are_recorded_once_and_only_for_a_recorded_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    with pytest.raises(StateError, match="03-20261127T090507Z"):
        state.record_pack_actions(_record(), ACTIONS)
    with pytest.raises(StateError, match="03-20261127T090507Z"):
        state.record_pack_actions(_record(), ())
    state.record_run(_record(), _history(), FACTS)
    state.record_pack_actions(_record(), ACTIONS)
    with pytest.raises(StateError, match="03-20261127T090507Z"):
        state.record_pack_actions(_record(), ACTIONS)


# --- the pack edit log (Story 5.6) ---


def _edit(record: RunRecord, version: int) -> PackEditEntry:
    return PackEditEntry(
        program_id=record.program_id,
        run_id=record.run_id,
        version=version,
        summary="Shorter decision title",
        locations=("decisions[0].title", "notes.risks[0]"),
        warnings=(EditWarningKind.PLACEHOLDER, EditWarningKind.UNCITED_CLAIM),
        recorded_at=RECORDED.replace(minute=10 + version),
    )


def test_the_edit_log_keeps_one_entry_per_version_in_order(tmp_path: Path) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    first = first_version_entry(record.program_id, record.run_id, RECORDED)
    for entry in (first, _edit(record, 2), _edit(record, 3)):
        state.record_pack_edit(entry)
    log = state.pack_edit_log("PRG-ERP", record.run_id)
    assert log == PackEditLog((first, _edit(record, 2), _edit(record, 3)))
    assert (log.version_count, log.edit_count) == (3, 2)


def test_the_edit_log_of_a_run_without_versions_is_empty(tmp_path: Path) -> None:
    state = _state(tmp_path)
    assert state.pack_edit_log("PRG-ERP", "03-20261127T090507Z") == PackEditLog(())
    state.record_run(_record(), _history(), FACTS)
    assert state.pack_edit_log("PRG-ERP", _record().run_id) == PackEditLog(())


def test_the_edit_log_is_per_run(tmp_path: Path) -> None:
    state = _state(tmp_path)
    one, two = _record(), _record(stamp="20261127T100000Z")
    for record in (one, two):
        state.record_run(record, _history(), FACTS)
    state.record_pack_edit(first_version_entry("PRG-ERP", one.run_id, RECORDED))
    assert state.pack_edit_log("PRG-ERP", two.run_id).version_count == 0


@pytest.mark.parametrize("version", [1, 3])
def test_a_version_that_is_not_the_next_is_refused(tmp_path: Path, version: int) -> None:
    state = _state(tmp_path)
    record = _record()
    state.record_run(record, _history(), FACTS)
    state.record_pack_edit(first_version_entry("PRG-ERP", record.run_id, RECORDED))
    entry = _edit(record, 2).model_copy(update={"version": version})
    with pytest.raises(StateError, match=f"version {version}"):
        state.record_pack_edit(entry)
    assert state.pack_edit_log("PRG-ERP", record.run_id).version_count == 1


def test_an_edit_of_an_unrecorded_run_is_refused(tmp_path: Path) -> None:
    state = _state(tmp_path)
    with pytest.raises(StateError, match="no such run"):
        state.record_pack_edit(first_version_entry("PRG-ERP", "03-20261127T090507Z", RECORDED))
