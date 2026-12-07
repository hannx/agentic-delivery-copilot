"""The ``copilot run`` command: start a Weekly Run, or fail with one clear message."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from demo_fake_followup import FakeOrchestrator
from mcp import Client
from typer.testing import CliRunner

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.source import DATASET_MODELS, WEEK_OPERATIONS, SourceOperation
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.eval_run import (
    DEFAULT_EVAL_ROOT,
    EvalFollowupAsker,
    EvalWeekRunner,
)
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.cli import main as cli_main
from delivery_copilot.cli.main import WeekOperation, create_app, report_evals
from delivery_copilot.domain.errors import (
    InvalidRequestError,
    ProgramConfigError,
    RunAlreadyFinalError,
    SourceUnavailableError,
    StaleComparisonError,
    StateError,
    UnknownProgramError,
    UnknownRunError,
    WeekAlreadyFinalError,
    WeekOutOfRangeError,
)
from delivery_copilot.domain.history import PreviousWeek, RunHistory
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.ports.source import SourcePort
from evals.command import EvalRequest
from evals.report_command import DEFAULT_REPORT_PATH, ReportRequest
from mcp_delivery_data.server import create_server

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
RUN_ID = "03-20261127T090507Z"


def _record() -> RunRecord:
    return RunRecord(
        run_id=RUN_ID,
        program_id="PRG-ERP",
        week=3,
        request=None,
        created_at=NOW,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


class _RunnerSpy:
    def __init__(
        self, error: Exception | None = None, previous: PreviousWeek | None = None
    ) -> None:
        self.error = error
        self.previous = previous
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> StartedRun:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        snapshot = WeekSnapshot(program_id="PRG-ERP", week=3, datasets={}, gaps=())
        folder = Path("runs/PRG-ERP") / RUN_ID
        return StartedRun(
            record=_record(),
            run_folder=folder,
            snapshot=snapshot,
            report_path=folder / "review" / "run-report.html",
            history=RunHistory(previous=self.previous),
        )


class _FinaliserSpy:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> FinalisedRun:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return FinalisedRun(
            record=_record(),
            final_folder=Path("runs/PRG-ERP") / RUN_ID / "final",
            finalised_at=NOW,
        )


def test_trace_export_is_passed_and_its_file_named(tmp_path: Path) -> None:
    spy = _RunnerSpy()
    (tmp_path / f"{RUN_ID}.trace.json").write_text("{}", encoding="utf-8")  # as the run wrote it
    code, out, _ = _invoke(
        spy, "run", "--program", "PRG-ERP", "--week", "3", "--trace-export", str(tmp_path)
    )
    assert code == 0
    assert spy.calls[0]["trace_export"] == tmp_path
    assert f"Trace export: {tmp_path / RUN_ID}.trace.json" in out.replace("\n", "")


def test_a_trace_export_that_was_not_written_is_not_named(tmp_path: Path) -> None:
    code, out, _ = _invoke(
        _RunnerSpy(), "run", "--program", "PRG-ERP", "--week", "3", "--trace-export", str(tmp_path)
    )
    assert code == 0
    assert "Trace export: " not in out
    assert "Trace export not written: see the warning above" in out


def test_without_trace_export_nothing_is_exported() -> None:
    spy = _RunnerSpy()
    _, out, _ = _invoke(spy, "run", "--program", "PRG-ERP", "--week", "3")
    assert "trace_export" not in spy.calls[0]
    assert "Trace export" not in out


class _LoggingSpy:
    def __init__(self) -> None:
        self.envs: list[Mapping[str, str] | None] = []

    def __call__(self, env: Mapping[str, str] | None = None) -> None:
        self.envs.append(env)


def _invoke(
    runner: _RunnerSpy, *args: str, finaliser: _FinaliserSpy | None = None
) -> tuple[int, str, str]:
    app = create_app(
        runner=runner,
        finaliser=finaliser or _FinaliserSpy(),
        env={},
        configure=_LoggingSpy(),
    )
    result = CliRunner().invoke(app, list(args))
    # Typer forces coloured output on CI (GITHUB_ACTIONS); compare plain text only.
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


def test_run_passes_program_week_and_request_and_names_the_folder() -> None:
    spy = _RunnerSpy()
    code, out, _ = _invoke(
        spy, "run", "--program", "PRG-ERP", "--week", "3", "--request", "Weekly cut"
    )
    assert code == 0
    assert spy.calls == [{"program_id": "PRG-ERP", "week": 3, "request": "Weekly cut", "env": {}}]
    assert str(Path("runs/PRG-ERP") / RUN_ID) in out
    assert f"Run Report: {Path('runs/PRG-ERP') / RUN_ID / 'review' / 'run-report.html'}" in out


def test_run_says_there_is_no_previous_final_week() -> None:
    code, out, _ = _invoke(_RunnerSpy(), "run", "--program", "PRG-ERP", "--week", "3")
    assert code == 0
    assert "No previous final week: no trends yet." in out


def test_run_names_the_final_week_it_compared_with() -> None:
    previous = PreviousWeek(run_id="02-20261120T090507Z", week=2, signals=(), figures=())
    code, out, _ = _invoke(
        _RunnerSpy(previous=previous), "run", "--program", "PRG-ERP", "--week", "3"
    )
    assert code == 0
    assert "Compared with final week 2 (run 02-20261120T090507Z)." in out


def test_finalise_passes_the_run_and_names_the_final_folder(tmp_path: Path) -> None:
    finaliser = _FinaliserSpy()
    code, out, _ = _invoke(_RunnerSpy(), "finalise", "--run", RUN_ID, finaliser=finaliser)
    assert code == 0
    assert finaliser.calls == [{"run_id": RUN_ID}]
    assert f"Run {RUN_ID} finalised: {Path('runs/PRG-ERP') / RUN_ID / 'final'}" in out
    code, _, _ = _invoke(
        _RunnerSpy(),
        "finalise",
        "--run",
        RUN_ID,
        "--program",
        "PRG-ERP",
        "--runs-dir",
        str(tmp_path),
        finaliser=finaliser,
    )
    assert code == 0
    assert finaliser.calls[1] == {"run_id": RUN_ID, "program_id": "PRG-ERP", "runs_dir": tmp_path}


@pytest.mark.parametrize(
    "error",
    [
        UnknownRunError("run 03-x is not recorded"),
        RunAlreadyFinalError("run 03-x is already final"),
        WeekAlreadyFinalError("week 3 of Program PRG-ERP already has a final run: 03-y"),
        StaleComparisonError("start a new run of week 4"),
        StateError("run 03-x is recorded for several Programs: A, B; give --program"),
    ],
)
def test_finalise_refusals_exit_1_with_the_message(error: Exception) -> None:
    code, out, err = _invoke(
        _RunnerSpy(), "finalise", "--run", RUN_ID, finaliser=_FinaliserSpy(error)
    )
    assert code == 1
    assert str(error) in err
    assert "Traceback" not in out + err


def test_disable_source_offers_exactly_the_week_operations() -> None:
    assert [operation.value for operation in WeekOperation] == [
        operation.value for operation in WEEK_OPERATIONS
    ]


def test_disable_source_passes_the_operations_in_order() -> None:
    spy = _RunnerSpy()
    code, _, _ = _invoke(
        spy,
        "run",
        "--program",
        "PRG-ERP",
        "--week",
        "3",
        "--disable-source",
        "get_transcripts",
        "--disable-source",
        "get_finance",
    )
    assert code == 0
    assert spy.calls[0]["disabled_operations"] == (
        SourceOperation.GET_TRANSCRIPTS,
        SourceOperation.GET_FINANCE,
    )


@pytest.mark.parametrize("value", ["list_programs", "get_nothing", ""])
def test_disable_source_accepts_week_operations_only(value: str) -> None:
    spy = _RunnerSpy()
    code, _, err = _invoke(
        spy, "run", "--program", "PRG-ERP", "--week", "3", "--disable-source", value
    )
    assert code == 2
    assert "--disable-source" in err
    assert spy.calls == []


def test_request_defaults_to_none_and_dirs_are_passed_when_given(tmp_path: Path) -> None:
    spy = _RunnerSpy()
    code, _, _ = _invoke(
        spy,
        "run",
        "--program",
        "PRG-ERP",
        "--week",
        "3",
        "--runs-dir",
        str(tmp_path / "runs"),
        "--config-dir",
        str(tmp_path / "cfg"),
    )
    assert code == 0
    assert spy.calls[0]["request"] is None
    assert spy.calls[0]["runs_dir"] == tmp_path / "runs"
    assert spy.calls[0]["config_dir"] == tmp_path / "cfg"


def test_logging_is_configured_with_the_env() -> None:
    logging_spy = _LoggingSpy()
    app = create_app(runner=_RunnerSpy(), finaliser=_FinaliserSpy(), env={}, configure=logging_spy)
    CliRunner().invoke(app, ["run", "--program", "PRG-ERP", "--week", "3"])
    assert logging_spy.envs == [{}]


@pytest.mark.parametrize(
    "error",
    [
        ProgramConfigError("Program config x.toml is invalid: thresholds.workstream_overspend"),
        UnknownProgramError("Program 'PRG-NOPE' is not configured; configured Programs: PRG-ERP"),
        WeekOutOfRangeError("week 11 is outside Program PRG-ERP (weeks 1-10)"),
        SourceUnavailableError("source mcp_delivery_data.server unavailable: OSError"),
        InvalidRequestError("request must not be blank"),
    ],
)
def test_known_errors_exit_1_with_the_message_and_no_traceback(error: Exception) -> None:
    code, out, err = _invoke(_RunnerSpy(error), "run", "--program", "PRG-ERP", "--week", "3")
    assert code == 1
    assert str(error) in err
    assert "Traceback" not in out + err


def test_week_must_be_a_number() -> None:
    code, _, _ = _invoke(_RunnerSpy(), "run", "--program", "PRG-ERP", "--week", "three")
    assert code == 2


@pytest.mark.parametrize("week", ["0", "-1"])
def test_week_below_one_is_refused_before_the_run_starts(week: str) -> None:
    spy = _RunnerSpy()
    code, _, _ = _invoke(spy, "run", "--program", "PRG-ERP", "--week", week)
    assert code == 2
    assert spy.calls == []


def test_installed_copilot_script_offers_the_run_command(venv_bin: Path) -> None:
    result = subprocess.run(
        [str(venv_bin / "copilot"), "--help"],
        capture_output=True,
        text=True,
        check=False,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert "run" in result.stdout.split()


CODE_ONLY_COPILOT = """
import runpy
import sys

from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.bootstrap import weekly_run


def refuse_query(**kwargs):
    raise SystemExit("a test subprocess reached the real Claude Agent SDK query")


ClaudeSdkLLM.__init__.__kwdefaults__["query"] = refuse_query
weekly_run.weekly_agent_steps = lambda config: ()
sys.argv = ["copilot", *sys.argv[1:]]
runpy.run_module("delivery_copilot.cli", run_name="__main__")
"""
"""Runs ``python -m delivery_copilot.cli`` code-only: the session's model-call guard does not
reach a subprocess, so the analysts are turned off and the SDK's ``query`` refuses."""


def _copilot(repo_root: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", CODE_ONLY_COPILOT, *args],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
        env=dict(os.environ),
    )


def test_end_to_end_run_against_the_real_stdio_source(repo_root: Path, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    result = _copilot(
        repo_root,
        "run",
        "--program",
        "PRG-ERP",
        "--week",
        "3",
        "--request",
        "Weekly cut",
        "--runs-dir",
        str(runs),
    )
    assert result.returncode == 0, result.stderr
    [folder] = (runs / "PRG-ERP").glob("??-*")
    assert folder.name.startswith("03-")
    assert str(folder.resolve()) in result.stdout
    assert (folder / "review").is_dir()
    record = json.loads((folder / "run.json").read_text())
    assert record["program_id"] == "PRG-ERP"
    assert record["week"] == 3
    assert record["request"] == "Weekly cut"
    assert record["status"] == "review"
    assert record["gaps"] == []
    assert len(record["datasets"]) == len(DATASET_MODELS)
    assert all(load["quarantined_count"] == 0 for load in record["datasets"])
    page = (folder / "review" / "run-report.html").read_text(encoding="utf-8")
    assert f"Run Report: {folder.resolve() / 'review' / 'run-report.html'}" in result.stdout
    for text in (
        "PRG-ERP",
        folder.name,
        "Synthetic data, fictional company",
        "For the DM only",
        "No data gaps: every source loaded in full.",
        "Unowned problems",
        "Client-caused delays",
        "No agent calls (code-only run): USD 0.0000",
    ):
        assert text in page
    assert re.search(r"https?:|//|@import|url\(", page) is None


def test_end_to_end_run_with_a_source_disabled(repo_root: Path, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    result = _copilot(
        repo_root,
        "run",
        "--program",
        "PRG-ERP",
        "--week",
        "3",
        "--disable-source",
        "get_transcripts",
        "--runs-dir",
        str(runs),
    )
    assert result.returncode == 0, result.stderr
    [folder] = (runs / "PRG-ERP").glob("??-*")
    record = json.loads((folder / "run.json").read_text())
    assert [gap["operation"] for gap in record["gaps"]] == ["get_transcripts"]
    assert record["source"]["disabled_operations"] == ["get_transcripts"]
    page = (folder / "review" / "run-report.html").read_text(encoding="utf-8")
    notice = page[page.index('id="data-gaps"') : page.index("</section>", page.index("data-gaps"))]
    for text in (
        "Transcripts",
        "get_transcripts",
        "missing",
        "the source is turned off for this run",
        "Datasets: transcripts",
        "Sections affected: ",
    ):
        assert text in notice


def test_end_to_end_bad_disable_value_creates_no_run_folder(
    repo_root: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    result = _copilot(
        repo_root,
        "run",
        "--program",
        "PRG-ERP",
        "--week",
        "3",
        "--disable-source",
        "list_programs",
        "--runs-dir",
        str(runs),
    )
    assert result.returncode == 2
    assert not runs.exists()


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("--program", "PRG-NOPE", "--week", "3"), "PRG-NOPE"),
        (("--program", "PRG-ERP", "--week", "11"), "1-10"),
        (("--program", "PRG-ERP", "--week", "3", "--request", "  "), "must not be blank"),
    ],
)
def test_end_to_end_refusals_create_no_run_folder(
    repo_root: Path, tmp_path: Path, args: tuple[str, ...], expected: str
) -> None:
    runs = tmp_path / "runs"
    result = _copilot(repo_root, "run", *args, "--runs-dir", str(runs))
    assert result.returncode == 1
    assert expected in result.stderr
    assert "Traceback" not in result.stderr
    assert not runs.exists() or not any(runs.rglob("*"))


def test_end_to_end_finalise_then_run_the_next_week(repo_root: Path, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    first = _copilot(
        repo_root, "run", "--program", "PRG-ERP", "--week", "3", "--runs-dir", str(runs)
    )
    assert first.returncode == 0, first.stderr
    assert "No previous final week: no trends yet." in first.stdout
    [folder] = (runs / "PRG-ERP").glob("03-*")
    done = _copilot(repo_root, "finalise", "--run", folder.name, "--runs-dir", str(runs))
    assert done.returncode == 0, done.stderr
    assert f"Run {folder.name} finalised" in done.stdout
    assert sorted(path.name for path in (folder / "final").iterdir()) == [
        "fact-registry.json",
        "manifest.json",
        "run-report.html",
        "signals.json",
    ]
    again = _copilot(repo_root, "finalise", "--run", folder.name, "--runs-dir", str(runs))
    assert again.returncode == 1
    assert "already final" in again.stderr
    second = _copilot(
        repo_root, "run", "--program", "PRG-ERP", "--week", "4", "--runs-dir", str(runs)
    )
    assert second.returncode == 0, second.stderr
    assert f"Compared with final week 3 (run {folder.name})." in second.stdout


# --- copilot eval ---


class _EvaluatorSpy:
    def __init__(self, code: int = 0) -> None:
        self.code = code
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> int:
        self.calls.append(kwargs)
        return self.code


def _invoke_eval(evaluator: Callable[..., int], *args: str) -> tuple[int, str, str]:
    app = create_app(
        runner=_RunnerSpy(),
        finaliser=_FinaliserSpy(),
        env={},
        configure=_LoggingSpy(),
        evaluator=evaluator,
    )
    result = CliRunner().invoke(app, ["eval", *args])
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


def test_eval_passes_its_options_to_the_evaluator(tmp_path: Path) -> None:
    spy = _EvaluatorSpy()

    code, _, _ = _invoke_eval(
        spy,
        "--seed",
        "dev",
        "--weeks",
        "1-10",
        "--repeats",
        "2",
        "--yes",
        "--eval-root",
        str(tmp_path),
    )

    assert code == 0
    assert spy.calls == [
        {
            "request": EvalRequest(seed="dev", weeks="1-10", repeats=2, assume_yes=True),
            "env": {},
            "eval_root": tmp_path,
        }
    ]


def test_eval_defaults_to_all_weeks_one_repeat_and_asking(tmp_path: Path) -> None:
    spy = _EvaluatorSpy()

    _invoke_eval(spy, "--seed", "heldout", "--allow-heldout")

    assert spy.calls[0]["request"] == EvalRequest(seed="heldout", allow_heldout=True)
    assert spy.calls[0]["eval_root"] is None


def test_eval_exits_with_the_evaluators_code() -> None:
    assert _invoke_eval(_EvaluatorSpy(code=1), "--seed", "dev")[0] == 1
    assert _invoke_eval(_EvaluatorSpy(code=2), "--seed", "dev")[0] == 2


@pytest.mark.parametrize("args", [["--seed", "prod"], [], ["--seed", "dev", "--repeats", "0"]])
def test_eval_usage_errors_exit_2(args: list[str]) -> None:
    spy = _EvaluatorSpy()

    assert _invoke_eval(spy, *args)[0] == 2
    assert spy.calls == []


def test_default_evaluator_refuses_heldout_and_creates_no_eval_folder(tmp_path: Path) -> None:
    app = create_app(env={}, configure=_LoggingSpy())

    result = CliRunner().invoke(
        app, ["eval", "--seed", "heldout", "--eval-root", str(tmp_path / "eval_runs")]
    )

    assert result.exit_code == 1
    assert "Error: --seed heldout needs --allow-heldout" in _plain(result.stderr)
    assert not (tmp_path / "eval_runs").exists()


def test_default_evaluator_refuses_a_bad_week_range_with_exit_2(tmp_path: Path) -> None:
    app = create_app(env={}, configure=_LoggingSpy())

    result = CliRunner().invoke(
        app, ["eval", "--seed", "dev", "--weeks", "5-2", "--eval-root", str(tmp_path / "e")]
    )

    assert result.exit_code == 2
    assert "Error: --weeks 5-2" in _plain(result.stderr)
    assert not (tmp_path / "e").exists()


def test_default_evaluator_runs_a_week_into_the_given_eval_root(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def in_process_source(config: SourceConfig) -> SourcePort:
        server = create_server()
        return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)

    def in_process_runner(**kwargs: Any) -> EvalWeekRunner:
        return EvalWeekRunner(
            **kwargs,
            agent_steps=(),
            source_factory=in_process_source,
            tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        )

    askers: list[EvalFollowupAsker] = []

    def in_process_asker(**kwargs: Any) -> EvalFollowupAsker:
        made = EvalFollowupAsker(
            **kwargs,
            source_factory=in_process_source,
            llm_factory=lambda context: FakeOrchestrator(context.tracer),
        )
        askers.append(made)
        return made

    monkeypatch.setattr(cli_main, "EvalWeekRunner", in_process_runner)
    monkeypatch.setattr(cli_main, "EvalFollowupAsker", in_process_asker)
    monkeypatch.setattr(cli_main, "weekly_agent_parts", lambda program_id: ())
    app = create_app(env={}, configure=_LoggingSpy())

    result = CliRunner().invoke(
        app,
        [
            "eval",
            "--seed",
            "dev",
            "--weeks",
            "1-1",
            "--yes",
            "--eval-root",
            str(tmp_path / "evals"),
            "--runs-dir",
            str(tmp_path / "runs"),
        ],
    )

    out = _plain(result.stdout)
    assert result.exit_code == 0, out + _plain(result.stderr)
    (eval_dir,) = (tmp_path / "evals").iterdir()
    assert eval_dir.name.startswith("eval-")
    assert (eval_dir / "result.json").is_file()
    assert (eval_dir / "dev-r1").is_dir()
    assert askers[0].env == {}
    assert "Follow-up case (UJ-1): pass" in out
    assert "trace: no trace" in out


def test_eval_on_the_repository_config_shows_an_estimate_and_asks_before_any_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs: list[int] = []

    class _NoRunner:
        def __init__(self, **kwargs: Any) -> None:
            pass

        def run_week(self, **kwargs: Any) -> StartedRun:
            runs.append(1)  # pragma: no cover - the eval must ask first
            raise AssertionError("a week ran before the eval was confirmed")  # pragma: no cover

    monkeypatch.setattr(cli_main, "EvalWeekRunner", _NoRunner)
    app = create_app(env={}, configure=_LoggingSpy())

    result = CliRunner().invoke(
        app,
        ["eval", "--seed", "dev", "--weeks", "1-1", "--eval-root", str(tmp_path)],
        input="n\n",
    )

    out = _plain(result.stdout)
    assert "The Weekly Run has agent steps (risk, finance, scope)" in out
    assert "Estimated cost:" in out
    assert "It then asks the answer key's Follow-up question once" in out
    assert "Run the eval (1 week runs and one Follow-up)?" in out
    assert runs == []


def test_eval_code_only_is_passed_to_the_evaluator() -> None:
    spy = _EvaluatorSpy()

    _invoke_eval(spy, "--seed", "dev", "--code-only")

    assert spy.calls[0]["request"] == EvalRequest(seed="dev", code_only=True)


def test_eval_smoke_is_passed_to_the_evaluator() -> None:
    spy = _EvaluatorSpy()

    _invoke_eval(spy, "--seed", "dev", "--smoke", "--code-only")

    assert spy.calls[0]["request"] == EvalRequest(seed="dev", smoke=True, code_only=True)


def test_default_evaluator_refuses_smoke_with_weeks_with_exit_2(tmp_path: Path) -> None:
    app = create_app(env={}, configure=_LoggingSpy())

    result = CliRunner().invoke(
        app, ["eval", "--seed", "dev", "--smoke", "--weeks", "8-8", "--eval-root", str(tmp_path)]
    )

    assert result.exit_code == 2
    assert "--smoke runs one week, once" in _plain(result.stderr)
    assert list(tmp_path.iterdir()) == []


def test_default_evaluator_code_only_runs_without_asking_or_agent_steps(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runners: list[EvalWeekRunner] = []

    def in_process_source(config: SourceConfig) -> SourcePort:
        server = create_server()
        return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)

    def in_process_runner(**kwargs: Any) -> EvalWeekRunner:
        made = EvalWeekRunner(
            **kwargs,
            source_factory=in_process_source,
            tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        )
        runners.append(made)
        return made

    monkeypatch.setattr(cli_main, "EvalWeekRunner", in_process_runner)
    app = create_app(env={}, configure=_LoggingSpy())

    result = CliRunner().invoke(
        app,
        [
            "eval",
            "--seed",
            "dev",
            "--weeks",
            "1-1",
            "--code-only",
            "--eval-root",
            str(tmp_path),
            "--runs-dir",
            str(tmp_path / "runs"),
        ],
    )

    out = _plain(result.stdout)
    assert result.exit_code == 0, out + _plain(result.stderr)
    assert "Code-only eval (--code-only)" in out
    assert "Run the eval" not in out
    assert "Trap and detail cases (code-scored):" in out
    assert "Follow-up case (UJ-1): not assessed (code-only run)" in out
    assert "Spend: $0.00" in out
    assert runners[0].agent_steps is None  # the CLI makes the code-only copy itself
    [result_file] = tmp_path.glob("*/result.json")
    [run] = json.loads(result_file.read_text())["execution"]["runs"]
    assert (run["agent_calls"], run["outputs"]["analysts_ran"]) == (0, False)


# --- SM-C3: the eval counts the misses the DM reported (Story 5.8) ---


def test_eval_passes_the_runs_dir_to_the_evaluator_only_when_given(tmp_path: Path) -> None:
    spy = _EvaluatorSpy()
    _invoke_eval(spy, "--seed", "dev", "--runs-dir", str(tmp_path))
    _invoke_eval(spy, "--seed", "dev")
    assert spy.calls[0]["runs_dir"] == tmp_path
    assert "runs_dir" not in spy.calls[1]


def _code_only_eval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, runs: Path
) -> tuple[int, str, dict[str, Any]]:
    def in_process_source(config: SourceConfig) -> SourcePort:
        server = create_server()
        return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)

    def in_process_runner(**kwargs: Any) -> EvalWeekRunner:
        return EvalWeekRunner(
            **kwargs,
            source_factory=in_process_source,
            tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        )

    monkeypatch.setattr(cli_main, "EvalWeekRunner", in_process_runner)
    app = create_app(env={}, configure=_LoggingSpy())
    eval_root = tmp_path / "evals"
    args = ["eval", "--seed", "dev", "--weeks", "1-1", "--code-only"]
    result = CliRunner().invoke(
        app, [*args, "--eval-root", str(eval_root), "--runs-dir", str(runs)]
    )
    [result_file] = eval_root.glob("*/result.json")
    out = _plain(result.stdout)
    assert result.exit_code == 0, out + _plain(result.stderr)
    return result.exit_code, out, json.loads(result_file.read_text())


def _logged(error_type: ErrorType, caught_by: CaughtBy) -> ErrorLogEntry:
    return ErrorLogEntry(
        program_id="PRG-ERP",
        run_id="05-20261202T090001Z",
        error_type=error_type,
        found_by="Delivery Manager" if caught_by is CaughtBy.PERSON else "citation_check",
        caught_by=caught_by,
        detail="code-written",
        recorded_at=NOW,
        note="seen in SteerCo" if caught_by is CaughtBy.PERSON else None,
    )


def test_eval_counts_the_person_caught_entries_of_the_dms_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = tmp_path / "runs"
    state = SqliteState(runs)
    for entry in (
        _logged(ErrorType.WRONG_SPEAKER, CaughtBy.PERSON),
        _logged(ErrorType.WRONG_CITATION, CaughtBy.CHECK),
        _logged(ErrorType.NUMBER_MISMATCH, CaughtBy.CHECK),
        _logged(ErrorType.PERSON_NAMED, CaughtBy.PERSON),
        _logged(ErrorType.UNSUPPORTED_CLAIM, CaughtBy.CHECK),
    ):
        state.record_error(entry)

    _, out, result = _code_only_eval(tmp_path, monkeypatch, runs)

    assert "Errors caught by people, missed by checks (SM-C3): 2\n" in out
    assert "  wrong_speaker: 1\n  person_named: 1\n" in out
    assert result["human_caught"]["total"] == 2
    assert len(state.error_log("PRG-ERP", "05-20261202T090001Z")) == 5


def test_eval_without_the_dms_state_counts_zero_and_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    runs = tmp_path / "runs"
    _, out, result = _code_only_eval(tmp_path, monkeypatch, runs)
    assert "Errors caught by people, missed by checks (SM-C3): 0\n" in out
    assert result["human_caught"] == {"total": 0, "by_type": []}
    assert not runs.exists()


# --- copilot eval-report ---


def _invoke_report(reporter: Callable[..., int], *args: str) -> tuple[int, str, str]:
    app = create_app(
        runner=_RunnerSpy(),
        finaliser=_FinaliserSpy(),
        env={},
        configure=_LoggingSpy(),
        eval_reporter=reporter,
    )
    result = CliRunner().invoke(app, ["eval-report", *args])
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


def test_eval_report_passes_its_options_to_the_reporter(tmp_path: Path) -> None:
    spy = _EvaluatorSpy()

    code, _, _ = _invoke_report(
        spy, "--eval-root", str(tmp_path / "e"), "--output", str(tmp_path / "r.md")
    )

    assert code == 0
    assert spy.calls == [{"eval_root": tmp_path / "e", "output": tmp_path / "r.md"}]


def test_eval_report_defaults_leave_both_paths_to_the_reporter() -> None:
    spy = _EvaluatorSpy()

    _invoke_report(spy)

    assert spy.calls == [{"eval_root": None, "output": None}]


def test_eval_report_defaults_to_eval_runs_and_evals_report_md(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: list[ReportRequest] = []

    def fake(request: ReportRequest, collaborators: object) -> int:
        del collaborators
        seen.append(request)
        return 0

    monkeypatch.setattr("delivery_copilot.cli.main.run_report_command", fake)

    assert report_evals(eval_root=None, output=None) == 0
    assert seen == [ReportRequest(eval_root=DEFAULT_EVAL_ROOT, output=DEFAULT_REPORT_PATH)]
    assert DEFAULT_EVAL_ROOT.name == "eval_runs"
    assert DEFAULT_REPORT_PATH.parts[-2:] == ("evals", "report.md")


def test_eval_report_exits_with_the_reporters_code() -> None:
    assert _invoke_report(_EvaluatorSpy(code=1))[0] == 1


def test_default_eval_report_writes_the_report_from_a_code_only_eval(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _code_only_eval(tmp_path, monkeypatch, tmp_path / "runs")
    app = create_app(env={}, configure=_LoggingSpy())
    output = tmp_path / "report.md"

    result = CliRunner().invoke(
        app, ["eval-report", "--eval-root", str(tmp_path / "evals"), "--output", str(output)]
    )

    assert result.exit_code == 0, _plain(result.stdout) + _plain(result.stderr)
    assert f"Eval report: {output}" in _plain(result.stdout)
    report = output.read_text(encoding="utf-8")
    assert "## Headline metrics (dev | held-out)" in report
    assert "The quoted dev eval is code-only" in report
    assert str(tmp_path) not in report
