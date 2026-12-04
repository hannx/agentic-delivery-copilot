"""Finalising a run: refusals first, then ``final/`` is written, then the finalisation recorded."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import pytest

from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.facts import Fact
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.final_pack import FinalPack
from delivery_copilot.application.finalise import FinalisedRun, finalise_run
from delivery_copilot.domain.errors import (
    RunAlreadyFinalError,
    RunNotInReviewError,
    StaleComparisonError,
    UnknownRunError,
    WeekAlreadyFinalError,
)
from delivery_copilot.domain.history import (
    PreviousWeek,
    RunHistory,
    StoredRun,
    TrackedSignal,
    key_figures,
)
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.overrides import Override, ReviewItem
from delivery_copilot.domain.runs import RunRecord

CREATED = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
FINALISED = datetime(2026, 11, 28, 17, 0, tzinfo=UTC)


def _record(week: int, stamp: str = "20261127T090507Z") -> RunRecord:
    return RunRecord(
        run_id=f"{week:02d}-{stamp}",
        program_id="PRG-ERP",
        week=week,
        request=None,
        created_at=CREATED,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


@dataclass
class _MemoryState:
    runs: dict[str, StoredRun] = field(default_factory=dict)
    order: list[str] = field(default_factory=list)
    actions: list[tuple[str, tuple[PreviousAction, ...]]] = field(default_factory=list)

    def record_error(self, entry: ErrorLogEntry) -> None:
        raise NotImplementedError  # pragma: no cover  # finalising runs no check

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        raise NotImplementedError  # pragma: no cover  # finalising reads no Error Log

    def record_run(self, record: RunRecord, history: RunHistory, facts: Iterable[Fact]) -> None:
        previous = None if history.previous is None else history.previous.run_id
        facts = tuple(facts)
        self.runs[record.run_id] = StoredRun(
            record, previous, history.signals, key_figures(facts), facts=facts
        )

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        stored = self.runs.get(run_id)
        return stored if stored is not None and stored.record.program_id == program_id else None

    def final_run_of_week(self, program_id: str, week: int) -> str | None:
        return next((r for r in self.order if self.runs[r].record.week == week), None)

    def latest_final_before(self, program_id: str, week: int) -> str | None:
        earlier = [r for r in self.order if self.runs[r].record.week < week]
        return max(earlier, key=lambda r: self.runs[r].record.week, default=None)

    def previous_final(self, program_id: str, week: int) -> PreviousWeek | None:
        raise NotImplementedError  # pragma: no cover  # finalising never compares

    def record_review_items(self, record: RunRecord, items: Sequence[ReviewItem]) -> None:
        raise NotImplementedError  # pragma: no cover  # finalising records no item

    def review_items(self, program_id: str, run_id: str) -> tuple[ReviewItem, ...]:
        raise NotImplementedError  # pragma: no cover

    def record_override(self, override: Override) -> None:
        raise NotImplementedError  # pragma: no cover

    def overrides(self, program_id: str, run_id: str) -> tuple[Override, ...]:
        raise NotImplementedError  # pragma: no cover

    def record_number_justification(self, justification: NumberJustification) -> None:
        raise NotImplementedError  # pragma: no cover

    def number_justifications(
        self, program_id: str, run_id: str
    ) -> tuple[NumberJustification, ...]:
        return ()

    def record_pack_actions(self, record: RunRecord, actions: Sequence[PreviousAction]) -> None:
        self.actions.append((record.run_id, tuple(actions)))

    def last_final_pack_actions(self, program_id: str, week: int) -> tuple[PreviousAction, ...]:
        raise NotImplementedError  # pragma: no cover  # the Weekly Run reads them

    def record_finalisation(self, record: RunRecord, finalised_at: datetime) -> None:
        stored = self.runs[record.run_id]
        self.runs[record.run_id] = StoredRun(
            stored.record,
            stored.previous_run_id,
            stored.signals,
            stored.figures,
            finalised_at,
            stored.facts,
        )
        self.order.append(record.run_id)


@dataclass
class _FakeRunStore:
    finalised: list[tuple[RunRecord, tuple[TrackedSignal, ...], tuple[Fact, ...]]] = field(
        default_factory=list
    )
    finalised_at: list[datetime] = field(default_factory=list)
    fail: bool = False

    def run_folder(self, record: RunRecord) -> Path:
        raise NotImplementedError  # pragma: no cover  # finalising names no folder

    def create_run(self, record: RunRecord) -> Path:
        raise NotImplementedError  # pragma: no cover

    def write_run_report(self, record: RunRecord, html: str) -> Path:
        raise NotImplementedError  # pragma: no cover

    def read_run_report(self, record: RunRecord) -> str:
        raise NotImplementedError  # pragma: no cover

    def finalise_run(
        self,
        record: RunRecord,
        *,
        signals: Sequence[TrackedSignal],
        facts: Sequence[Fact],
        finalised_at: datetime,
        pack_files: Mapping[str, bytes],
    ) -> Path:
        if self.fail:
            raise RunNotInReviewError(f"run {record.run_id} has no Run Report page in review")
        self.finalised.append((record, tuple(signals), tuple(facts)))
        self.finalised_at.append(finalised_at)
        return Path("runs") / record.program_id / record.run_id / "final"


class _FixedClock:
    def now(self) -> datetime:
        return FINALISED


@dataclass
class _Harness:
    state: _MemoryState = field(default_factory=_MemoryState)
    store: _FakeRunStore = field(default_factory=_FakeRunStore)

    def add(self, record: RunRecord, previous: str | None = None) -> RunRecord:
        prior = None if previous is None else PreviousWeek(previous, 0, (), ())
        self.state.record_run(record, RunHistory(previous=prior), ())
        return record

    def finalise(self, run_id: str) -> FinalisedRun:
        return finalise_run(
            program_id="PRG-ERP",
            run_id=run_id,
            state=self.state,
            run_store=self.store,
            clock=_FixedClock(),
        )


def test_a_run_in_review_is_finalised_and_recorded_final() -> None:
    harness = _Harness()
    record = harness.add(_record(3))
    finalised = harness.finalise(record.run_id)
    assert finalised.record == record
    assert finalised.final_folder == Path("runs/PRG-ERP") / record.run_id / "final"
    assert finalised.finalised_at == FINALISED
    assert [entry[0] for entry in harness.store.finalised] == [record]
    assert harness.store.finalised_at == [FINALISED]
    stored = harness.state.stored_run("PRG-ERP", record.run_id)
    assert stored is not None
    assert stored.status == "final"


def test_an_unknown_run_is_refused() -> None:
    harness = _Harness()
    with pytest.raises(UnknownRunError, match="03-20261127T090507Z"):
        harness.finalise("03-20261127T090507Z")
    assert harness.store.finalised == []


def test_a_final_run_is_not_finalised_again() -> None:
    harness = _Harness()
    record = harness.add(_record(3))
    harness.finalise(record.run_id)
    with pytest.raises(RunAlreadyFinalError, match=record.run_id):
        harness.finalise(record.run_id)
    assert len(harness.store.finalised) == 1


def test_a_second_final_run_of_a_week_is_refused_naming_the_first() -> None:
    harness = _Harness()
    first = harness.add(_record(3))
    second = harness.add(_record(3, "20261127T100000Z"))
    harness.finalise(first.run_id)
    with pytest.raises(WeekAlreadyFinalError, match=first.run_id):
        harness.finalise(second.run_id)
    assert len(harness.store.finalised) == 1


def test_a_run_made_before_the_previous_week_was_finalised_is_stale() -> None:
    harness = _Harness()
    week_3 = harness.add(_record(3))
    week_4 = harness.add(_record(4))  # made while week 3 was in review: compared with nothing
    harness.finalise(week_3.run_id)
    with pytest.raises(StaleComparisonError, match="start a new run of week 4"):
        harness.finalise(week_4.run_id)
    assert len(harness.store.finalised) == 1


def test_a_run_compared_with_the_previous_final_week_is_finalised() -> None:
    harness = _Harness()
    week_3 = harness.add(_record(3))
    harness.finalise(week_3.run_id)
    week_4 = harness.add(_record(4), previous=week_3.run_id)
    assert harness.finalise(week_4.run_id).record == week_4


def test_files_are_written_before_the_finalisation_is_recorded() -> None:
    harness = _Harness(store=_FakeRunStore(fail=True))
    record = harness.add(_record(3))
    with pytest.raises(RunNotInReviewError, match=record.run_id):
        harness.finalise(record.run_id)
    stored = harness.state.stored_run("PRG-ERP", record.run_id)
    assert stored is not None
    assert stored.status == "review"


def test_an_earlier_week_is_not_finalised_once_a_later_week_is_final() -> None:
    harness = _Harness()
    week_3 = harness.add(_record(3))
    week_4 = harness.add(_record(4))  # compared with nothing, as no week was final
    harness.finalise(week_4.run_id)
    with pytest.raises(StaleComparisonError, match="finalised in order") as refused:
        harness.finalise(week_3.run_id)
    assert week_4.run_id in str(refused.value)
    assert len(harness.store.finalised) == 1


def test_weeks_are_finalised_in_order_in_the_sqlite_state(tmp_path: Path) -> None:
    state = SqliteState(tmp_path / "runs")
    store = _FakeRunStore()
    week_3, week_4 = _record(3), _record(4)
    for record in (week_3, week_4):
        state.record_run(record, RunHistory(), ())

    def finalise(run_id: str) -> FinalisedRun:
        return finalise_run(
            program_id="PRG-ERP", run_id=run_id, state=state, run_store=store, clock=_FixedClock()
        )

    finalise(week_4.run_id)
    with pytest.raises(StaleComparisonError, match=f"run {week_4.run_id}.*finalised in order"):
        finalise(week_3.run_id)
    stored = state.stored_run("PRG-ERP", week_3.run_id)
    assert stored is not None
    assert stored.status == "review"


def test_the_packs_files_and_open_actions_are_final_with_the_run() -> None:
    harness = _Harness()
    record = harness.add(_record(3))
    action = PreviousAction(description="Confirm the date", due_date=CREATED.date())
    finalised = finalise_run(
        program_id="PRG-ERP",
        run_id=record.run_id,
        state=harness.state,
        run_store=harness.store,
        clock=_FixedClock(),
        pack_builder=lambda _stored: FinalPack({"steerco-pack.pptx": b"deck"}, (action,)),
    )
    assert finalised.pack_files == ("steerco-pack.pptx",)
    assert harness.state.actions == [(record.run_id, (action,))]
