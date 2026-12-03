"""``copilot edit``: one typed command, what changed, warnings, versions, refusals."""

from __future__ import annotations

import functools
import re
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo_fake_run import run_demo_week
from sample_pack_draft import sample_draft
from typer.testing import CliRunner

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.pack_edits import AppliedEdit, save_first_pack_version
from delivery_copilot.bootstrap.pack_edit import edit_pack_weekly
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.errors import (
    NoPackDraftError,
    PackEditCallError,
    PackEditRejectedError,
    RunAlreadyFinalError,
    UnknownRunError,
)
from delivery_copilot.domain.pack_edits import PackEditCommand
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.llm import LLMPort

RUN_ID = "05-20261201T090508Z"
START = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
_ANSI_ESCAPE = re.compile(r"\x1b\[[0-9;]*m")


def _plain(text: str) -> str:
    return _ANSI_ESCAPE.sub("", text)


class _Unused:
    def __call__(self, **kwargs: object) -> object:
        raise NotImplementedError  # pragma: no cover  # only edit runs here


def _ignore_logging(env: Mapping[str, str] | None = None) -> None:
    del env


def _invoke(editor: object, *args: str) -> tuple[int, str, str]:
    app = create_app(
        runner=_Unused(),  # type: ignore[arg-type]  # never called
        finaliser=_Unused(),  # type: ignore[arg-type]  # never called
        evaluator=_Unused(),  # type: ignore[arg-type]  # never called
        editor=editor,  # type: ignore[arg-type]  # a spy or a partial of the real root
        env={},
        configure=_ignore_logging,
    )
    result = CliRunner().invoke(app, ["edit", *args])
    # Typer forces coloured output on CI (GITHUB_ACTIONS); compare plain text only.
    return result.exit_code, _plain(result.stdout), _plain(result.stderr)


class _Spy:
    def __init__(self, error: Exception) -> None:
        self.error = error
        self.calls: list[dict[str, object]] = []

    def __call__(self, **kwargs: object) -> AppliedEdit:
        self.calls.append(kwargs)
        raise self.error


def test_the_request_is_passed_as_one_typed_command_with_the_options() -> None:
    spy = _Spy(UnknownRunError("run x is not recorded"))
    _invoke(
        spy,
        *("--run", RUN_ID, "Shorten it", "--program", "PRG-ERP"),
        *("--runs-dir", "r", "--config-dir", "c"),
    )
    assert spy.calls == [
        {
            "command": PackEditCommand(run_id=RUN_ID, request="Shorten it"),
            "env": {},
            "program_id": "PRG-ERP",
            "runs_dir": Path("r"),
            "config_dir": Path("c"),
        }
    ]


def test_a_blank_request_is_refused_before_the_root_is_called() -> None:
    spy = _Spy(UnknownRunError("unused"))
    code, out, err = _invoke(spy, "--run", RUN_ID, "  ")
    assert (code, out) == (1, "")
    assert err.startswith("Error: an edit needs a request")
    assert spy.calls == []


@pytest.mark.parametrize(
    "error",
    [
        NoPackDraftError(f"run {RUN_ID} has no SteerCo Pack draft in review"),
        PackEditRejectedError("the edit names no client text at nope"),
        PackEditCallError("the conversational editor's call failed"),
        RunAlreadyFinalError(f"run {RUN_ID} is already final"),
        UnknownRunError(f"run {RUN_ID} is not recorded"),
    ],
)
def test_refusals_exit_1_with_one_error_line(error: Exception) -> None:
    code, out, err = _invoke(_Spy(error), "--run", RUN_ID, "Shorten it")
    assert (code, out, err) == (1, "", f"Error: {error}\n")


# --- through the real composition root, with a fake editor ---


class _Clock:
    def __init__(self) -> None:
        self.current = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def _root(runs: Path, output: PackEditOutput) -> tuple[functools.partial[AppliedEdit], FakeLLM]:
    llm = FakeLLM({AgentRole.CONVERSATIONAL_EDITOR: [output]})

    def factory(context: AgentRunContext) -> LLMPort:
        return llm

    return functools.partial(edit_pack_weekly, clock=_Clock(), llm_factory=factory), llm


def _run_with_v1(runs: Path) -> str:
    started = run_demo_week(week=5, runs_dir=runs, config_dir=DEFAULT_CONFIG_DIR, clock=_Clock())
    save_first_pack_version(
        sample_draft(),
        record=started.record,
        store=FileRunStore(runs),
        edit_log=SqliteState(runs),
        clock=_Clock(),
    )
    return started.record.run_id


def test_a_clean_edit_prints_each_change_and_every_version(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_id = _run_with_v1(runs)
    edit = PackEditOutput(
        summary="Shorter decision title",
        changes=(TextChange(location="decisions[0].title", new_text="A third rehearsal helps"),),
    )
    root, llm = _root(runs, edit)

    code, out, err = _invoke(root, "--run", run_id, "Shorten the title", "--runs-dir", str(runs))

    assert (code, err) == (0, "")
    assert len(llm.requests) == 1
    assert llm.requests[0].role is AgentRole.CONVERSATIONAL_EDITOR
    v1 = FileRunStore(runs).pack_version_path(_record(runs, run_id), 1)
    v2 = v1.with_name("steerco-pack-v2.json")
    assert v2.is_file()
    assert out == (
        f"SteerCo Pack version 2 of run {run_id} written.\n"
        "Changed:\n"
        "- decisions[0].title: "
        '"Approving a third migration rehearsal protects the go-live date" → '
        '"A third rehearsal helps"\n'
        "Warnings: none\n"
        "Versions:\n"
        f"- v1: {v1}\n"
        f"- v2: {v2}\n"
        "Edit log: 2 versions, 1 edit.\n"
    )


def _record(runs: Path, run_id: str) -> RunRecord:
    stored = SqliteState(runs).stored_run("PRG-ERP", run_id)
    assert stored is not None
    return stored.record


def test_a_warned_edit_prints_one_warning_per_kind_and_location(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_id = _run_with_v1(runs)
    edit = PackEditOutput(
        summary="Risk note and approval",
        changes=(
            TextChange(location="notes.risks[0]", new_text="Say spend is EUR 2.6 million."),
            TextChange(location="decisions[0].approval", new_text="[Owner] approves it"),
            TextChange(location="risks.so_what[0].text", new_text="Escalate if it slips"),
        ),
    )
    root, _ = _root(runs, edit)

    code, out, _ = _invoke(root, "--run", run_id, "Change three things", "--runs-dir", str(runs))

    assert code == 0
    warnings = [line for line in out.splitlines() if line.startswith("- warning ")]
    assert [line.split(":", 1)[0] for line in warnings] == [
        "- warning number_not_from_source at notes.risks[0]",
        "- warning placeholder at decisions[0].approval",
        "- warning uncited_claim at risks.so_what[0].text",
    ]
    assert "Edit log: 2 versions, 1 edit.\n" in out
