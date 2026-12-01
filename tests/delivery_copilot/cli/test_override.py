"""The ``copilot override`` commands: one typed command per kind, a reason always (FR-25)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from pathlib import Path

import pytest
from demo_fake_run import run_demo_week
from typer.testing import CliRunner

from delivery_contracts.answer_key import RagStatus
from delivery_copilot.application.overrides import RecordedOverride
from delivery_copilot.bootstrap.weekly_run import override_weekly
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.errors import (
    RunAlreadyFinalError,
    RunReportRegenerationError,
    UnknownOverrideTargetError,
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

RUN_ID = "05-20261201T090508Z"
NOW = datetime(2026, 12, 1, 10, 0, tzinfo=UTC)
REPORT = Path("runs/PRG-ERP") / RUN_ID / "review" / "run-report.html"
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


class _OverriderSpy:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> RecordedOverride:
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        override = Override(
            program_id="PRG-ERP",
            run_id=RUN_ID,
            week=5,
            kind=OverrideKind.RAG_STATUS,
            target_id="WS-FIN",
            original="Green",
            value="Red",
            reason="Slipped",
            recorded_at=NOW,
            direction=OverrideDirection.HARDENING,
        )
        return RecordedOverride(override=override, report_path=REPORT)


class _Unused:
    def __call__(self, **kwargs: object) -> object:
        raise NotImplementedError  # pragma: no cover  # only override commands run here


def _ignore_logging(env: Mapping[str, str] | None = None) -> None:
    del env


def _invoke(overrider: object, *args: str, answer: str | None = None) -> tuple[int, str, str]:
    app = create_app(
        runner=_Unused(),  # type: ignore[arg-type]  # never called
        finaliser=_Unused(),  # type: ignore[arg-type]  # never called
        evaluator=_Unused(),  # type: ignore[arg-type]  # never called
        overrider=overrider,  # type: ignore[arg-type]  # a spy or the real composition root
        env={},
        configure=_ignore_logging,
    )
    result = CliRunner().invoke(app, ["override", *args], input=answer)
    # Typer forces coloured output on CI (GITHUB_ACTIONS); compare plain text only.
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


def _command(spy: _OverriderSpy) -> OverrideCommand:
    [call] = spy.calls
    command = call["command"]
    assert isinstance(
        command, RagStatusOverride | RiskScoreOverride | FalsePositiveOverride | CRCandidateOverride
    )
    return command


def test_rag_status_passes_one_typed_command_and_says_what_was_recorded() -> None:
    spy = _OverriderSpy()
    code, out, _ = _invoke(
        spy,
        "rag-status",
        "--run",
        RUN_ID,
        "--target",
        "WS-FIN",
        "--status",
        "Red",
        "--reason",
        "Slipped",
    )
    assert code == 0
    assert spy.calls[0].keys() == {"command"}
    assert _command(spy) == RagStatusOverride(
        kind="rag_status", run_id=RUN_ID, target_id="WS-FIN", status=RagStatus.RED, reason="Slipped"
    )
    assert f"Override recorded on run {RUN_ID}: RAG Status WS-FIN, Green -> Red (hardening)." in out
    assert f"Run Report: {REPORT}" in out


def test_each_kind_builds_its_own_command_and_passes_program_and_runs_dir(tmp_path: Path) -> None:
    where = ("--run", RUN_ID, "--program", "PRG-ERP", "--runs-dir", str(tmp_path))
    cases: list[tuple[list[str], OverrideCommand]] = [
        (
            ["risk-score", *where, "--target", "SIG-005-006", "--likelihood", "2", "--impact", "3"],
            RiskScoreOverride(
                kind="risk_score", run_id=RUN_ID, target_id="SIG-005-006", likelihood=2,
                impact=3, reason="Why",
            ),
        ),
        (
            ["false-positive", *where, "--target", "SIG-005-001"],
            FalsePositiveOverride(
                kind="signal", run_id=RUN_ID, target_id="SIG-005-001", reason="Why"
            ),
        ),
        (
            ["cr-candidate", *where, "--target", "SIG-005-007", "--decision", "rejected"],
            CRCandidateOverride(
                kind="cr_candidate", run_id=RUN_ID, target_id="SIG-005-007",
                decision=CRDecision.REJECTED, reason="Why",
            ),
        ),
    ]  # fmt: skip
    for args, expected in cases:
        spy = _OverriderSpy()
        code, _, _ = _invoke(spy, *args, "--reason", "Why")
        assert code == 0
        assert _command(spy) == expected
        assert spy.calls[0]["program_id"] == "PRG-ERP"
        assert spy.calls[0]["runs_dir"] == tmp_path


def test_without_reason_the_dm_is_asked_and_her_answer_is_the_reason() -> None:
    spy = _OverriderSpy()
    code, out, _ = _invoke(
        spy, "false-positive", "--run", RUN_ID, "--target", "SIG-005-001", answer="Duplicate\n"
    )
    assert code == 0
    assert "Reason for the Override" in out
    assert _command(spy).reason == "Duplicate"


@pytest.mark.parametrize("answer", ["\n", "   \n"])
def test_an_empty_answer_records_nothing_and_exits_1(answer: str) -> None:
    spy = _OverriderSpy()
    code, _, err = _invoke(
        spy, "false-positive", "--run", RUN_ID, "--target", "SIG-005-001", answer=answer
    )
    assert code == 1
    assert err.startswith("Error: an Override needs a reason")
    assert spy.calls == []


def test_a_blank_reason_option_is_refused_without_asking() -> None:
    spy = _OverriderSpy()
    code, out, err = _invoke(
        spy, "false-positive", "--run", RUN_ID, "--target", "SIG-005-001", "--reason", " "
    )
    assert code == 1
    assert "Reason for the Override" not in out
    assert err.startswith("Error: an Override needs a reason")
    assert spy.calls == []


def test_an_invalid_value_is_refused_with_the_field_named() -> None:
    spy = _OverriderSpy()
    code, _, err = _invoke(
        spy,
        "risk-score",
        "--run",
        RUN_ID,
        "--target",
        "SIG-005-006",
        "--likelihood",
        "7",
        "--impact",
        "3",
        "--reason",
        "Why",
    )
    assert code == 1
    assert err.startswith("Error: invalid Override: likelihood:")
    assert spy.calls == []


@pytest.mark.parametrize(
    "error",
    [
        UnknownOverrideTargetError("WS-X is not a rag_status Review Item; valid: WS-FIN"),
        RunAlreadyFinalError(f"run {RUN_ID} is already final"),
        UnknownRunError(f"run {RUN_ID} is not recorded"),
        RunReportRegenerationError("the Run Report page in review has no Overrides section"),
    ],
)
def test_refusals_exit_1_with_the_message(error: Exception) -> None:
    code, _, err = _invoke(
        _OverriderSpy(error),
        "rag-status",
        "--run",
        RUN_ID,
        "--target",
        "WS-X",
        "--status",
        "Red",
        "--reason",
        "Why",
    )
    assert code == 1
    assert err == f"Error: {error}\n"


def test_status_and_decision_offer_only_their_values() -> None:
    code, _, _ = _invoke(
        _OverriderSpy(), "rag-status", "--run", RUN_ID, "--target", "WS-FIN", "--status", "Blue"
    )
    assert code == 2
    code, _, _ = _invoke(
        _OverriderSpy(), "cr-candidate", "--run", RUN_ID, "--target", "S", "--decision", "maybe"
    )
    assert code == 2


def test_end_to_end_override_on_a_demo_run(repo_root: Path, tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    started = run_demo_week(week=5, runs_dir=runs, config_dir=repo_root / "config" / "programs")
    run_id = started.record.run_id
    args = ("--run", run_id, "--runs-dir", str(runs))
    code, out, err = _invoke(
        override_weekly, "rag-status", *args, "--target", "WS-FIN", "--status", "Red",
        "--reason", "Cutover slipped",
    )  # fmt: skip
    assert (code, err) == (0, "")
    assert f"Override recorded on run {run_id}: RAG Status WS-FIN, Green -> Red (hardening)." in out
    page = started.report_path.read_text(encoding="utf-8")
    assert "Green \N{RIGHTWARDS ARROW} Red" in page
    code, _, err = _invoke(
        override_weekly, "rag-status", *args, "--target", "WS-XYZ", "--status", "Red",
        "--reason", "Typo",
    )  # fmt: skip
    assert code == 1
    assert err == (
        f"Error: WS-XYZ is not a rag_status Review Item of run {run_id}; valid: WS-FIN, MS-05\n"
    )
