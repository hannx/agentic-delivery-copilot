"""``copilot ask``: a Follow-up question on a recorded run, printed as plain text (Story 6.2)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from demo_fake_followup import FakeOrchestrator
from demo_fake_run import in_process_source, run_demo_week
from typer.testing import CliRunner

from delivery_contracts.followup import FollowupAnswer
from delivery_copilot.application.followup import AnsweredFollowup
from delivery_copilot.bootstrap.followup import ask_weekly
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.errors import (
    InvalidRequestError,
    SourceChangedError,
    UnknownRunError,
)
from delivery_copilot.domain.followup import FollowupRecord

RUN_ID = "05-20261202T090000Z"
FU = "fu-20261202T100000Z"
NOW = datetime(2026, 12, 2, 10, 0, tzinfo=UTC)
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


def _answered(answered: bool = True) -> AnsweredFollowup:
    answer = FollowupAnswer.model_validate(
        {
            "claims": [
                {
                    "text": "[[fact:pareto_sku_count.program]] SKUs",
                    "basis": "fact",
                    "citations": [{"kind": "fact", "fact_id": "pareto_sku_count.program"}],
                }
            ]
        }
    )
    followup = FollowupRecord.model_validate(
        {
            "followup_id": FU,
            "program_id": "PRG-ERP",
            "run_id": RUN_ID,
            "week": 5,
            "run_status": "review",
            "question": "Which SKUs?",
            "asked_at": NOW,
            "folder": f"followups/{FU}",
            "status": AgentPartStatus.COMPLETED if answered else AgentPartStatus.FAILED,
            "status_text": "Completed" if answered else "Failed",
            "answer": answer if answered else None,
        }
    )
    text = "1. 8 SKUs [fact]" if answered else "No answer: the call did not complete. Failed."
    return AnsweredFollowup(
        followup=followup,
        report_path=Path("runs/PRG-ERP") / RUN_ID / "followups" / FU / "followup-report.html",
        answer_text=text,
    )


class _AskerSpy:
    def __init__(self, result: AnsweredFollowup | Exception) -> None:
        self.result = result
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> AnsweredFollowup:
        self.calls.append(kwargs)
        if isinstance(self.result, Exception):
            raise self.result
        return self.result


def _noop(env: Mapping[str, str] | None) -> None:
    del env


def _invoke(asker: _AskerSpy, *args: str) -> tuple[int, str, str]:
    app = create_app(env={}, configure=_noop, asker=asker)
    result = CliRunner().invoke(app, list(args))
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


def test_ask_passes_the_run_and_question_and_prints_the_answer_and_page() -> None:
    asker = _AskerSpy(_answered())
    code, out, _ = _invoke(asker, "ask", "--run", RUN_ID, "Which SKUs?")
    assert code == 0
    assert asker.calls == [{"run_id": RUN_ID, "question": "Which SKUs?", "env": {}}]
    assert out.splitlines() == [
        f"Follow-up {FU} on run {RUN_ID} (week 5, review)",
        "Question: Which SKUs?",
        "1. 8 SKUs [fact]",
        f"Follow-up Run Report: {Path('runs/PRG-ERP') / RUN_ID / 'followups' / FU}"
        "/followup-report.html",
    ]


def test_ask_passes_program_runs_dir_and_config_dir(tmp_path: Path) -> None:
    asker = _AskerSpy(_answered())
    _invoke(
        asker,
        "ask",
        "--run",
        RUN_ID,
        "--program",
        "PRG-ERP",
        "--runs-dir",
        str(tmp_path / "runs"),
        "--config-dir",
        str(tmp_path / "config"),
        "Q?",
    )
    assert asker.calls[0]["program_id"] == "PRG-ERP"
    assert asker.calls[0]["runs_dir"] == tmp_path / "runs"
    assert asker.calls[0]["config_dir"] == tmp_path / "config"


def test_no_answer_prints_why_and_exits_one() -> None:
    code, out, _ = _invoke(_AskerSpy(_answered(answered=False)), "ask", "--run", RUN_ID, "Q?")
    assert code == 1
    assert "No answer: the call did not complete. Failed." in out
    assert "Follow-up Run Report: " in out


@pytest.mark.parametrize(
    "error",
    [
        UnknownRunError(f"run {RUN_ID} is not recorded in any Program's state under runs"),
        InvalidRequestError("the question must not be blank"),
        SourceChangedError("the source no longer gives the week run 05 recorded"),
    ],
)
def test_ask_refusals_exit_one_with_the_message(error: Exception) -> None:
    code, out, err = _invoke(_AskerSpy(error), "ask", "--run", RUN_ID, "Q?")
    assert code == 1
    assert err.strip() == f"Error: {error}"
    assert "Traceback" not in out + err


def test_ask_needs_a_run_and_a_question() -> None:
    code, _, _ = _invoke(_AskerSpy(_answered()), "ask", "Q?")
    assert code == 2
    code, _, _ = _invoke(_AskerSpy(_answered()), "ask", "--run", RUN_ID)
    assert code == 2


def test_ask_end_to_end_on_a_demo_run(tmp_path: Path, repo_root: Path) -> None:
    runs = tmp_path / "runs"
    config_dir = repo_root / "config" / "programs"
    started = run_demo_week(week=5, runs_dir=runs, config_dir=config_dir, clock=_At(NOW))

    # Any: the CLI's keywords, checked by ask_weekly itself.
    def asker(**kwargs: Any) -> AnsweredFollowup:
        return ask_weekly(
            **kwargs,
            source_factory=in_process_source,
            clock=_At(NOW + timedelta(hours=1)),
            llm_factory=lambda context: FakeOrchestrator(context.tracer),
        )

    app = create_app(env={}, configure=_noop, asker=asker)
    result = CliRunner().invoke(
        app,
        ["ask", "--run", started.record.run_id, "--runs-dir", str(runs), "Which SKUs block?"],
    )
    out = _plain(result.stdout)
    assert result.exit_code == 0, out + _plain(result.stderr)
    assert "Question: Which SKUs block?" in out
    assert "1. 8 of 40 SKUs (SKU-" in out
    assert "[[fact:" not in out


class _At:
    def __init__(self, moment: datetime) -> None:
        self.moment = moment

    def now(self) -> datetime:
        return self.moment
