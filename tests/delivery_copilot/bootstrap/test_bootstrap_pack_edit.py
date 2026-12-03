"""The composition root of ``copilot edit``: real state and run folders, a fake editor."""

from __future__ import annotations

import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from demo_fake_run import run_demo_week
from sample_pack_draft import sample_draft

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import STATE_FILE, SqliteState
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.pack_edits import save_first_pack_version
from delivery_copilot.bootstrap.pack_edit import edit_pack_weekly
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR
from delivery_copilot.domain.errors import NoPackDraftError, UnknownRunError
from delivery_copilot.domain.pack_edits import PackEditCommand
from delivery_copilot.ports.llm import LLMPort

START = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
EDIT = PackEditOutput(
    summary="Shorter decision title",
    changes=(TextChange(location="decisions[0].title", new_text="A third rehearsal helps"),),
)


class _Clock:
    def __init__(self) -> None:
        self.current = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


class _Editor:
    def __init__(self) -> None:
        self.contexts: list[AgentRunContext] = []
        self.llm = FakeLLM({AgentRole.CONVERSATIONAL_EDITOR: [EDIT]})

    def __call__(self, context: AgentRunContext) -> LLMPort:
        self.contexts.append(context)
        return self.llm


def _run_with_first_version(runs: Path, *, first: bool = True) -> str:
    started = run_demo_week(week=5, runs_dir=runs, config_dir=DEFAULT_CONFIG_DIR, clock=_Clock())
    if first:
        save_first_pack_version(
            sample_draft(),
            record=started.record,
            store=FileRunStore(runs),
            edit_log=SqliteState(runs),
            clock=_Clock(),
        )
    return started.record.run_id


def test_an_edit_writes_v2_and_its_log_row_in_the_programs_state(tmp_path: Path) -> None:
    runs = tmp_path / "runs"
    run_id = _run_with_first_version(runs)
    editor = _Editor()

    applied = edit_pack_weekly(
        command=PackEditCommand(run_id=run_id, request="Shorten the first title"),
        runs_dir=runs,
        env={},
        clock=_Clock(),
        llm_factory=editor,
    )

    assert len(editor.llm.requests) == 1
    config = load_program_config(DEFAULT_CONFIG_DIR, "PRG-ERP")
    assert editor.llm.requests[0].max_budget_usd == config.run_budget.max_budget_usd
    [context] = editor.contexts
    assert (context.program_id, context.run_id) == ("PRG-ERP", run_id)
    assert context.run_folder == FileRunStore(runs).run_folder(applied.record)
    assert applied.version_paths[1].name == "steerco-pack-v2.json"
    assert all(path.is_file() for path in applied.version_paths)
    log = SqliteState(runs).pack_edit_log("PRG-ERP", run_id)
    assert (log.version_count, log.edit_count) == (2, 1)
    with closing(sqlite3.connect(runs / "PRG-ERP" / STATE_FILE)) as connection:
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("UPDATE pack_edit_log SET summary = 'x'")
        with pytest.raises(sqlite3.IntegrityError, match="append-only"):
            connection.execute("DELETE FROM pack_edit_log")


def test_a_run_without_a_first_version_is_refused_before_any_model_is_built(
    tmp_path: Path,
) -> None:
    runs = tmp_path / "runs"
    run_id = _run_with_first_version(runs, first=False)
    editor = _Editor()
    with pytest.raises(NoPackDraftError):
        edit_pack_weekly(
            command=PackEditCommand(run_id=run_id, request="r"),
            program_id="PRG-ERP",
            runs_dir=runs,
            env={},
            llm_factory=editor,
        )
    assert editor.contexts == []


def test_an_unknown_run_is_refused(tmp_path: Path) -> None:
    with pytest.raises(UnknownRunError):
        edit_pack_weekly(
            command=PackEditCommand(run_id="05-20261201T090508Z", request="r"),
            runs_dir=tmp_path / "runs",
            env={},
            llm_factory=_Editor(),
        )
