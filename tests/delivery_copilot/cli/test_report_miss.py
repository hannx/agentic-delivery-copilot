"""``copilot report-miss``: one typed command, a note always, refusals with one message."""

from __future__ import annotations

import functools
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo_fake_run import in_process_source, run_demo_week
from typer.testing import CliRunner

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_copilot.bootstrap.report_miss import report_miss_weekly, reported_misses
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.errors import (
    SourceChangedError,
    UnknownMissItemError,
    UnknownRunError,
)
from delivery_copilot.domain.miss_reports import ReportMissCommand

RUN_ID = "05-20261201T090508Z"
NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")
WHERE = ("--run", RUN_ID, "--type", "wrong_speaker", "--item", "TR-05-2-U02")


def _plain(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


class _ReporterSpy:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> ErrorLogEntry:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        command = kwargs["command"]
        assert isinstance(command, ReportMissCommand)
        return ErrorLogEntry(
            program_id="PRG-ERP",
            run_id=command.run_id,
            error_type=command.error_type,
            source_refs=(command.item_id,),
            found_by="Delivery Manager",
            caught_by=CaughtBy.PERSON,
            detail="code-written",
            recorded_at=NOW,
            note=command.note,
        )


class _Unused:
    def __call__(self, **kwargs: object) -> object:
        raise NotImplementedError  # pragma: no cover  # only report-miss runs here


def _ignore_logging(env: Mapping[str, str] | None = None) -> None:
    del env


def _invoke(reporter: object, *args: str, answer: str | None = None) -> tuple[int, str, str]:
    app = create_app(
        runner=_Unused(),  # type: ignore[arg-type]  # never called
        finaliser=_Unused(),  # type: ignore[arg-type]  # never called
        evaluator=_Unused(),  # type: ignore[arg-type]  # never called
        reporter=reporter,  # type: ignore[arg-type]  # a spy
        env={},
        configure=_ignore_logging,
    )
    result = CliRunner().invoke(app, ["report-miss", *args], input=answer)
    # Typer forces coloured output on CI (GITHUB_ACTIONS); compare plain text only.
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


def test_a_miss_is_passed_as_one_typed_command_and_confirmed() -> None:
    spy = _ReporterSpy()
    code, out, err = _invoke(spy, *WHERE, "--note", "The vendor said it")
    assert (code, err) == (0, "")
    assert spy.calls == [
        {
            "command": ReportMissCommand(
                run_id=RUN_ID,
                error_type=ErrorType.WRONG_SPEAKER,
                item_id="TR-05-2-U02",
                note="The vendor said it",
            )
        }
    ]
    assert out == (
        f"Miss recorded on run {RUN_ID}: wrong_speaker on TR-05-2-U02 "
        "(caught by person, Delivery Manager).\n"
    )


def test_program_and_runs_dir_are_passed_when_given(tmp_path: Path) -> None:
    spy = _ReporterSpy()
    code, _, _ = _invoke(
        spy, *WHERE, "--note", "n", "--program", "PRG-ERP", "--runs-dir", str(tmp_path)
    )
    assert code == 0
    assert spy.calls[0]["program_id"] == "PRG-ERP"
    assert spy.calls[0]["runs_dir"] == tmp_path


def test_without_note_the_dm_is_asked_and_her_answer_is_the_note() -> None:
    spy = _ReporterSpy()
    code, out, _ = _invoke(spy, *WHERE, answer="Wrong person quoted\n")
    assert code == 0
    assert "Note on the miss" in out
    command = spy.calls[0]["command"]
    assert isinstance(command, ReportMissCommand)
    assert command.note == "Wrong person quoted"


@pytest.mark.parametrize("answer", ["\n", "   \n"])
def test_an_empty_answer_records_nothing_and_exits_1(answer: str) -> None:
    spy = _ReporterSpy()
    code, _, err = _invoke(spy, *WHERE, answer=answer)
    assert code == 1
    assert err.startswith("Error: a reported miss needs a note")
    assert err.count("\n") == 1
    assert spy.calls == []


@pytest.mark.parametrize("error_type", ["typo", "budget_exhausted"])
def test_a_type_a_person_does_not_report_is_refused_listing_the_reportable_ones(
    error_type: str,
) -> None:
    spy = _ReporterSpy()
    code, _, err = _invoke(
        spy, "--run", RUN_ID, "--type", error_type, "--item", "X-1", "--note", "n"
    )
    assert code == 1
    assert err.startswith("Error: the error type is not one a person reports")
    assert "wrong_citation, wrong_speaker" in err
    assert spy.calls == []


@pytest.mark.parametrize(
    "error",
    [
        UnknownMissItemError(
            f"WI-NOPE is not a record, Signal, Review Item or fact of run {RUN_ID}; "
            "nothing was recorded"
        ),
        UnknownRunError(f"run {RUN_ID} is not recorded"),
        SourceChangedError("the source no longer gives the week"),
    ],
)
def test_refusals_exit_1_with_one_error_line(error: Exception) -> None:
    code, out, err = _invoke(_ReporterSpy(error), *WHERE, "--note", "n")
    assert code == 1
    assert out == ""
    assert err == f"Error: {error}\n"


class _FixedClock:
    def now(self) -> datetime:
        return NOW


class _TickingClock:
    def __init__(self) -> None:
        self.current = NOW - timedelta(hours=2)

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def test_the_cli_drives_the_real_composition_root_with_program_and_runs_dir(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    run_id = run_demo_week(
        week=5, runs_dir=runs, config_dir=DEFAULT_CONFIG_DIR, clock=_TickingClock()
    ).record.run_id
    reporter = functools.partial(
        report_miss_weekly, source_factory=in_process_source, clock=_FixedClock()
    )

    code, out, err = _invoke(
        reporter,
        "--run",
        run_id,
        "--type",
        "wrong_speaker",
        "--item",
        "TR-05-2-U02",
        "--note",
        "The vendor said it",
        "--program",
        "PRG-ERP",
        "--runs-dir",
        str(runs),
    )

    assert (code, err) == (0, "")
    assert out.startswith(f"Miss recorded on run {run_id}: wrong_speaker on TR-05-2-U02")
    [entry] = reported_misses("PRG-ERP", runs)
    assert (entry.run_id, entry.note, entry.recorded_at) == (run_id, "The vendor said it", NOW)
