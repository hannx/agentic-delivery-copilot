"""Starting a Weekly Run: check Program and week, load the week, create the run (FR-9, AD-14)."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path

import anyio
import pytest

from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.source import SourceOperation
from delivery_copilot.application.weekly_run import StartedRun, start_weekly_run
from delivery_copilot.domain.errors import (
    InvalidRequestError,
    RunFolderExistsError,
    UnknownProgramError,
    WeekOutOfRangeError,
)
from delivery_copilot.domain.runs import GapReason, RunRecord, SourceGap, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, TraceEvent

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
RUN_ID = "03-20261127T090507Z"
PROGRAM = Program(program_id="PRG-ERP", name="Test Program", start_date=date(2026, 3, 2), weeks=10)
GAP = SourceGap(
    operation=SourceOperation.GET_TRANSCRIPTS, datasets=("transcripts",), reason=GapReason.TIMEOUT
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


@dataclass
class _FakeSource:
    programs: tuple[Program, ...] = (PROGRAM,)
    gaps: tuple[SourceGap, ...] = ()
    loaded: list[tuple[str, int]] = field(default_factory=list)
    listed: int = 0

    async def list_programs(self) -> tuple[Program, ...]:
        self.listed += 1
        return self.programs

    async def load_week(self, program_id: str, week: int) -> WeekSnapshot:
        self.loaded.append((program_id, week))
        empty: ValidationResult[Program] = ValidationResult(valid=(), quarantined=())
        datasets: Mapping[str, ValidationResult[Program]] = {"program": empty}
        return WeekSnapshot(program_id=program_id, week=week, datasets=datasets, gaps=self.gaps)


@dataclass
class _FakeRunStore:
    records: list[RunRecord] = field(default_factory=list)
    exists: bool = False

    def create_run(self, record: RunRecord) -> Path:
        if self.exists:
            raise RunFolderExistsError("exists")
        self.records.append(record)
        return Path("runs") / record.program_id / record.run_id


class _FixedClock:
    def now(self) -> datetime:
        return NOW


@dataclass
class _FakeTracer:
    run_id: str
    flushes: int = 0

    def record(self, event: TraceEvent) -> None:
        pass  # pragma: no cover  # the use case records nothing yet

    def cost_summary(self) -> RunCost:
        raise NotImplementedError  # pragma: no cover

    def flush(self) -> None:
        self.flushes += 1


@dataclass
class _Harness:
    config: ProgramConfig
    source: _FakeSource = field(default_factory=_FakeSource)
    store: _FakeRunStore = field(default_factory=_FakeRunStore)
    tracers: list[_FakeTracer] = field(default_factory=list)

    def tracer(self, run_id: str) -> _FakeTracer:
        tracer = _FakeTracer(run_id)
        self.tracers.append(tracer)
        return tracer

    def start(self, week: int = 3, request: str | None = "Weekly cut") -> StartedRun:
        async def run() -> StartedRun:
            return await start_weekly_run(
                config=self.config,
                week=week,
                request=request,
                source=self.source,
                run_store=self.store,
                clock=_FixedClock(),
                tracer_factory=self.tracer,
            )

        return anyio.run(run)


def test_creates_a_run_in_review_holding_the_request(config: ProgramConfig) -> None:
    harness = _Harness(config)
    started = harness.start()
    assert harness.source.loaded == [("PRG-ERP", 3)]
    assert harness.store.records == [started.record]
    assert started.record.run_id == RUN_ID
    assert started.record.status == "review"
    assert started.record.request == "Weekly cut"
    assert started.record.created_at == NOW
    assert started.run_folder == Path("runs/PRG-ERP") / RUN_ID


def test_request_is_stored_verbatim(config: ProgramConfig) -> None:
    request = "  Weekly cut: focus on WS-INT  "
    assert _Harness(config).start(request=request).record.request == request


def test_no_request_is_stored_as_none(config: ProgramConfig) -> None:
    assert _Harness(config).start(request=None).record.request is None


@pytest.mark.parametrize("request_text", ["", "   ", "\n"])
def test_blank_request_is_refused_before_the_source_is_read(
    config: ProgramConfig, request_text: str
) -> None:
    harness = _Harness(config)
    with pytest.raises(InvalidRequestError, match="request must not be blank"):
        harness.start(request=request_text)
    assert harness.source.listed == 0
    assert harness.store.records == []


def test_tracer_is_built_with_the_run_id_and_flushed(config: ProgramConfig) -> None:
    harness = _Harness(config)
    harness.start()
    assert [(tracer.run_id, tracer.flushes) for tracer in harness.tracers] == [(RUN_ID, 1)]


def test_tracer_is_flushed_even_when_the_run_fails(config: ProgramConfig) -> None:
    harness = _Harness(config, store=_FakeRunStore(exists=True))
    with pytest.raises(RunFolderExistsError):
        harness.start()
    assert [tracer.flushes for tracer in harness.tracers] == [1]


def test_configured_program_the_source_does_not_serve_is_refused(config: ProgramConfig) -> None:
    other = PROGRAM.model_copy(update={"program_id": "PRG-OTHER"})
    harness = _Harness(config, source=_FakeSource(programs=(other,)))
    with pytest.raises(UnknownProgramError) as caught:
        harness.start()
    assert "PRG-ERP" in str(caught.value)
    assert "PRG-OTHER" in str(caught.value)
    assert harness.source.loaded == []
    assert harness.store.records == []
    assert harness.tracers == []


@pytest.mark.parametrize("week", [0, 11, -1])
def test_week_outside_the_program_is_refused(config: ProgramConfig, week: int) -> None:
    harness = _Harness(config)
    with pytest.raises(WeekOutOfRangeError, match="1-10"):
        harness.start(week=week)
    assert harness.source.loaded == []
    assert harness.store.records == []
    assert harness.tracers == []


def test_data_gaps_are_recorded_in_the_run(config: ProgramConfig) -> None:
    harness = _Harness(config, source=_FakeSource(gaps=(GAP,)))
    started = harness.start()
    assert started.record.gaps == (GAP,)
    assert started.snapshot.gaps == (GAP,)
