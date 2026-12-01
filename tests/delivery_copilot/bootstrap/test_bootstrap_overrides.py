"""AC (Story 5.1): Overrides on a real run, recorded in the state and shown on its page.

Seed 42 week 5 runs through the real pipeline with the demo's canned analyst outputs (no
model): RAG WS-FIN Green and MS-05 Amber, a Risk on FIN-484 with Risk Score 12 (likelihood
4 times impact 3), a Risk merged into code's DEP-01 Signal, and one CR Candidate. Overrides
go through the composition root into the run's SQLite state and its review page.
"""

from __future__ import annotations

import shutil
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo_fake_run import FakeAnalysts, main, risk_output, run_demo_week

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.state_sqlite import STATE_FILE, SqliteState
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.weekly_run import finalise_weekly, override_weekly
from delivery_copilot.domain.errors import (
    RunAlreadyFinalError,
    RunReportRegenerationError,
    UnknownRunError,
)
from delivery_copilot.domain.override_commands import (
    CRCandidateOverride,
    CRDecision,
    FalsePositiveOverride,
    OverrideCommand,
    OverrideKind,
    RagStatusOverride,
    RiskScoreOverride,
)
from delivery_copilot.domain.overrides import Override, OverrideDirection
from delivery_copilot.domain.report_section_overrides import BEGIN_MARKER, END_MARKER

START = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)


class _Clock:
    """Each reading one second later, so each run gets its own run ID."""

    def __init__(self) -> None:
        self.ticks = 0

    def now(self) -> datetime:
        self.ticks += 1
        return START + timedelta(seconds=self.ticks)


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


@pytest.fixture
def clock() -> _Clock:
    return _Clock()


def _section(page: str, key: str) -> str:
    start = page.index(f'id="section-{key}"')
    return page[start : page.index("</section>", start)]


def _page(started: StartedRun) -> str:
    return started.report_path.read_text(encoding="utf-8")


def _week(
    config_dir: Path,
    runs: Path,
    clock: _Clock,
    week: int = 5,
    analysts: FakeAnalysts | None = None,
    disabled: tuple[SourceOperation, ...] = (),
) -> StartedRun:
    return run_demo_week(
        week=week,
        runs_dir=runs,
        config_dir=config_dir,
        clock=clock,
        analysts=analysts,
        disabled_operations=disabled,
    )


def _override(runs: Path, clock: _Clock, command: OverrideCommand) -> Override:
    return override_weekly(command=command, runs_dir=runs, clock=clock).override


def _red(run_id: str) -> RagStatusOverride:
    return RagStatusOverride(
        kind="rag_status",
        run_id=run_id,
        target_id="WS-FIN",
        status=RagStatus.RED,
        reason="Cutover rehearsal slipped twice",
    )


def _risk_id(started: StartedRun) -> str:
    [signal] = [s for s in started.signals if s.anchors.work_item_ids == ("FIN-484",)]
    return signal.signal_id


def _dep_signal(started: StartedRun) -> str:
    [signal] = [s for s in started.computed.signals if s.anchors.dependency_ids == ("DEP-01",)]
    return signal.signal_id


def _candidate(started: StartedRun) -> str:
    [signal] = [s for s in started.signals if s.description.startswith("CR Candidate")]
    return signal.signal_id


def test_a_run_in_review_records_each_kind_and_its_page_shows_original_and_value(
    config_dir: Path, tmp_path: Path, clock: _Clock
) -> None:
    runs = tmp_path / "runs"
    started = _week(config_dir, runs, clock)
    run_id = started.record.run_id
    assert "No Override in effect" in _section(_page(started), "overrides")

    red = _override(runs, clock, _red(run_id))
    score = _override(
        runs,
        clock,
        RiskScoreOverride(
            kind="risk_score",
            run_id=run_id,
            target_id=_risk_id(started),
            likelihood=2,
            impact=3,
            reason="Configuration is ahead of plan",
        ),
    )
    false_positive = _override(
        runs,
        clock,
        FalsePositiveOverride(
            kind="signal",
            run_id=run_id,
            target_id=_dep_signal(started),
            reason="The extract was unblocked on Friday",
        ),
    )
    accepted = _override(
        runs,
        clock,
        CRCandidateOverride(
            kind="cr_candidate",
            run_id=run_id,
            target_id=_candidate(started),
            decision=CRDecision.ACCEPTED,
            reason="The client asked for it in writing",
        ),
    )

    stored = SqliteState(runs).overrides("PRG-ERP", run_id)
    assert stored == (red, score, false_positive, accepted)
    assert [(o.kind, o.original, o.value, o.direction) for o in stored] == [
        (OverrideKind.RAG_STATUS, "Green", "Red", OverrideDirection.HARDENING),
        (
            OverrideKind.RISK_SCORE,
            "12",
            "6 (likelihood 2 \N{MULTIPLICATION SIGN} impact 3)",
            OverrideDirection.SOFTENING,
        ),
        (OverrideKind.SIGNAL, "Raised (Critical)", "False positive", OverrideDirection.SOFTENING),
        (OverrideKind.CR_CANDIDATE, "Proposed", "Accepted", OverrideDirection.HARDENING),
    ]
    assert {(o.role, o.week, o.program_id) for o in stored} == {("Delivery Manager", 5, "PRG-ERP")}
    page = _page(started)
    section = _section(page, "overrides")
    assert "Green \N{RIGHTWARDS ARROW} Red" in section
    assert "Cutover rehearsal slipped twice" in section
    assert "12 \N{RIGHTWARDS ARROW} 6 (likelihood 2" in section
    assert "2 softening, 2 hardening, 0 unchanged, 0 not comparable." in section
    # The other sections keep the copilot's proposals (G-4).
    assert "Workstream WS-FIN: Green" in _section(page, "raid")
    assert page.count(BEGIN_MARKER) == page.count(END_MARKER) == 1


def test_cannot_assess_is_overridden_as_not_comparable(
    config_dir: Path, tmp_path: Path, clock: _Clock
) -> None:
    runs = tmp_path / "runs"
    started = _week(config_dir, runs, clock, disabled=(SourceOperation.GET_FINANCE,))
    command = _red(started.record.run_id).model_copy(update={"status": RagStatus.AMBER})
    override = _override(runs, clock, command)
    assert (override.original, override.value) == ("Cannot assess", "Amber")
    assert override.direction is OverrideDirection.NOT_COMPARABLE
    assert "Cannot assess \N{RIGHTWARDS ARROW} Amber" in _section(_page(started), "overrides")


def test_the_new_tables_refuse_update_and_delete(
    config_dir: Path, tmp_path: Path, clock: _Clock
) -> None:
    runs = tmp_path / "runs"
    started = _week(config_dir, runs, clock)
    _override(runs, clock, _red(started.record.run_id))
    with closing(sqlite3.connect(runs / "PRG-ERP" / STATE_FILE)) as connection:
        for table in ("overrides", "review_items"):
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                connection.execute(f"UPDATE {table} SET target_id = target_id")  # noqa: S608
            with pytest.raises(sqlite3.IntegrityError, match="append-only"):
                connection.execute(f"DELETE FROM {table}")  # noqa: S608


def test_week_6_carries_unchanged_overrides_and_lapses_changed_ones(
    config_dir: Path, tmp_path: Path, clock: _Clock
) -> None:
    runs = tmp_path / "runs"
    week_5 = _week(config_dir, runs, clock)
    run_5 = week_5.record.run_id
    _override(runs, clock, _red(run_5))
    _override(
        runs,
        clock,
        FalsePositiveOverride(
            kind="signal", run_id=run_5, target_id=_risk_id(week_5), reason="Not a real risk"
        ),
    )
    finalise_weekly(run_id=run_5, runs_dir=runs, clock=clock)

    week_6 = _week(config_dir, runs, clock, week=6, analysts=FakeAnalysts(risk_output("Amber")))
    section = _section(_page(week_6), "overrides")
    assert _risk_id(week_6) == _risk_id(week_5)
    assert "Carried from final week 5" in section
    assert "Raised (Elevated) \N{RIGHTWARDS ARROW} False positive" in section
    lapsed = section[section.index("Lapsed Overrides") :]
    assert "<strong>WS-FIN</strong> (RAG Status): Green \N{RIGHTWARDS ARROW} Red" in lapsed
    assert "the copilot&#39;s proposal changed from Green to Amber" in lapsed
    # Week 6's own counts start at zero: carried Overrides were counted in week 5.
    assert "0 softening, 0 hardening" in section

    # An Override on week 6 regenerates the section through the handler: carried and lapsed
    # Overrides of week 5 stay, next to the new row.
    _override(
        runs,
        clock,
        RagStatusOverride(
            kind="rag_status",
            run_id=week_6.record.run_id,
            target_id="MS-05",
            status=RagStatus.RED,
            reason="The rehearsal date is lost",
        ),
    )
    section = _section(_page(week_6), "overrides")
    assert "Amber \N{RIGHTWARDS ARROW} Red" in section
    assert "The rehearsal date is lost" in section
    assert "Raised (Elevated) \N{RIGHTWARDS ARROW} False positive" in section
    assert "Carried from final week 5" in section
    lapsed = section[section.index("Lapsed Overrides") :]
    assert "<strong>WS-FIN</strong> (RAG Status): Green \N{RIGHTWARDS ARROW} Red" in lapsed
    assert "0 softening, 1 hardening" in section


def test_a_final_run_takes_no_override(config_dir: Path, tmp_path: Path, clock: _Clock) -> None:
    runs = tmp_path / "runs"
    started = _week(config_dir, runs, clock)
    finalise_weekly(run_id=started.record.run_id, runs_dir=runs, clock=clock)
    with pytest.raises(RunAlreadyFinalError):
        _override(runs, clock, _red(started.record.run_id))
    assert SqliteState(runs).overrides("PRG-ERP", started.record.run_id) == ()


def test_an_unknown_run_is_refused(tmp_path: Path, clock: _Clock) -> None:
    with pytest.raises(UnknownRunError):
        _override(tmp_path / "runs", clock, _red("05-20261201T090508Z"))


def test_a_page_made_before_overrides_records_nothing(
    config_dir: Path, tmp_path: Path, clock: _Clock
) -> None:
    runs = tmp_path / "runs"
    started = _week(config_dir, runs, clock)
    page = _page(started)
    old = page[: page.index(BEGIN_MARKER)] + page[page.index(END_MARKER) + len(END_MARKER) :]
    started.report_path.write_text(old, encoding="utf-8")
    with pytest.raises(RunReportRegenerationError):
        _override(runs, clock, _red(started.record.run_id))
    assert SqliteState(runs).overrides("PRG-ERP", started.record.run_id) == ()
    assert _page(started) == old


def test_the_demo_script_runs_a_week_without_a_model_and_says_what_to_try(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = tmp_path / "runs"
    assert main(["--week", "5", "--runs-dir", str(runs)]) == 0
    out = capsys.readouterr().out
    [folder] = (runs / "PRG-ERP").glob("05-*")
    assert f"Run {folder.name} created (fake analysts, no model call)." in out
    assert f"copilot override rag-status --run {folder.name} --runs-dir {runs}" in out
    assert (folder / "review" / "run-report.html").is_file()


def test_the_demo_script_reports_a_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["--week", "99", "--runs-dir", str(tmp_path / "runs")]) == 1
    assert capsys.readouterr().err.startswith("Error: week 99 is outside Program PRG-ERP")
