"""Drafting the SteerCo Pack inside a Weekly Run: never fails the run, keeps within its cap."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

import pytest
from demo_fake_run import CALL_COST, FakeAnalysts, run_demo_week
from pydantic import BaseModel
from sample_run_pack import run_core_output, run_cover_output, run_rest_output
from typer.testing import CliRunner

from delivery_contracts.error_log import ErrorLogEntry, ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.cli.main import create_app
from delivery_copilot.domain.cover_message import PLACEHOLDER_BULLETS
from delivery_copilot.domain.pack_draft import CUT_SLIDES
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.ports.llm import LLMBudgetExceededError, LLMCallError, LLMConfigError, LLMPort


class _Model(FakeAnalysts):
    """The demo's analysts and a Pack writer that answers (or raises) in turn."""

    def __init__(self, *pack: BaseModel | BaseException, cost: Decimal | None = CALL_COST) -> None:
        super().__init__()
        self.pack = pack
        self.cost = cost
        self.llm: FakeLLM | None = None

    def __call__(self, context: AgentRunContext) -> LLMPort:
        canned: dict[AgentRole, list[BaseModel | BaseException]] = {
            role: [output] for role, output in self.outputs.items()
        }
        canned[AgentRole.PACK_WRITER] = list(self.pack)
        self.llm = FakeLLM(canned, tracer=context.tracer, cost_usd=self.cost)
        return self.llm

    @property
    def pack_caps(self) -> list[Decimal | None]:
        assert self.llm is not None
        return [r.max_budget_usd for r in self.llm.requests if r.role is AgentRole.PACK_WRITER]


def _run(runs: Path, model: _Model) -> StartedRun:
    return run_demo_week(week=5, runs_dir=runs, analysts=model, draft_pack=True)


def _entries(runs: Path, started: StartedRun) -> list[ErrorLogEntry]:
    log = SqliteState(runs).error_log("PRG-ERP", started.record.run_id)
    kinds = {ErrorType.AGENT_CALL_FAILED, ErrorType.BUDGET_EXHAUSTED}
    return [entry for entry in log if entry.error_type in kinds]


def _version(runs: Path, started: StartedRun) -> PackVersion:
    return FileRunStore(runs).read_pack_version(started.record, 1)


def _page(started: StartedRun) -> str:
    return started.report_path.read_text(encoding="utf-8")


def test_a_run_drafts_the_pack_and_saves_version_1_with_its_files(tmp_path: Path) -> None:
    model = _Model(run_core_output(), run_rest_output(), run_cover_output())
    started = _run(tmp_path, model)
    folder = started.run_folder / "review" / "pack"
    assert sorted(path.name for path in folder.iterdir()) == [
        "cover-message-v1.txt",
        "steerco-pack-v1.json",
        "steerco-pack-v1.pptx",
    ]
    assert _version(tmp_path, started).cover_message == run_cover_output()
    log = SqliteState(tmp_path).pack_edit_log("PRG-ERP", started.record.run_id)
    assert [entry.summary for entry in log.entries] == ["first draft"]
    assert _entries(tmp_path, started) == []
    assert "Open in version 1 when this run was drafted" in _page(started)
    assert "[Owner]" in _page(started)
    budget = started.record.agent_budget
    assert budget is not None
    assert budget.calls == 6
    assert budget.cost_usd == 6 * CALL_COST
    context = started.record.pack_context
    assert context is not None
    assert str(context.meeting_date) == "2026-04-08"
    left = Decimal(5) - 3 * CALL_COST
    assert (
        model.pack_caps[:2] == [left * 6 / 7 / 6] * 2
    )  # two drafts, four revisions, one cover message
    assert model.pack_caps[2] == left - 2 * CALL_COST


@pytest.mark.parametrize(
    "error", [LLMCallError("x", detail="exit 1"), LLMConfigError("x"), RuntimeError("secret")]
)
def test_a_failing_core_call_leaves_a_run_without_a_pack(tmp_path: Path, error: Exception) -> None:
    started = _run(tmp_path, _Model(error))
    assert started.pack is not None
    assert started.pack.version is None
    assert not (started.run_folder / "review" / "pack").exists()
    [entry] = _entries(tmp_path, started)
    assert entry.error_type is ErrorType.AGENT_CALL_FAILED
    assert entry.run_id == started.record.run_id
    page = _page(started)
    assert "<strong>SteerCo Pack</strong>" in page
    assert "This run drafted no SteerCo Pack." in page
    assert "secret" not in page
    assert started.record.pack_context is None


def test_a_failing_rest_call_keeps_the_core(tmp_path: Path) -> None:
    started = _run(
        tmp_path, _Model(run_core_output(), LLMBudgetExceededError("x"), run_cover_output())
    )
    assert _version(tmp_path, started).cut_slides == CUT_SLIDES
    assert [e.error_type for e in _entries(tmp_path, started)] == [ErrorType.AGENT_CALL_FAILED]
    assert "Budget, Actions and Appendix slides" in _page(started)


def test_a_failing_cover_call_leaves_placeholder_bullets(tmp_path: Path) -> None:
    started = _run(tmp_path, _Model(run_core_output(), run_rest_output(), LLMCallError("x")))
    assert _version(tmp_path, started).cover_message == PLACEHOLDER_BULLETS
    assert [e.error_type for e in _entries(tmp_path, started)] == [ErrorType.AGENT_CALL_FAILED]
    assert "[Where we are on plan]" in _page(started)


@pytest.mark.parametrize("cost", [Decimal("1.7"), None])
def test_at_the_cap_or_with_an_unknown_spend_no_pack_call_is_made(
    tmp_path: Path, cost: Decimal | None
) -> None:
    model = _Model(run_core_output(), run_rest_output(), run_cover_output(), cost=cost)
    started = _run(tmp_path, model)
    assert model.pack_caps == []
    assert [e.error_type for e in _entries(tmp_path, started)][-1:] == [ErrorType.BUDGET_EXHAUSTED]
    assert "SteerCo Pack not drafted" in _entries(tmp_path, started)[-1].detail
    assert "<strong>SteerCo Pack</strong>" in _page(started)


def test_the_cli_names_the_pack_and_how_to_change_it_or_what_is_missing(tmp_path: Path) -> None:
    def printed(*pack: BaseModel | BaseException) -> str:
        started = _run(tmp_path / str(len(pack)), _Model(*pack))
        app = create_app(runner=lambda **_: started, env={}, configure=lambda _env: None)
        result = CliRunner().invoke(app, ["run", "--program", "PRG-ERP", "--week", "5"])
        return f"{started.record.run_id}\n{result.stdout}"

    drafted = printed(run_core_output(), run_rest_output(), run_cover_output())
    run_id = drafted.split("\n", 1)[0]
    assert "steerco-pack-v1.pptx" in drafted
    assert f'copilot edit --run {run_id} "<request>"' in drafted
    assert "Notice: SteerCo Pack: Failed" in printed(LLMCallError("x"))


def test_when_the_pack_spends_the_cap_the_cover_message_is_not_called(tmp_path: Path) -> None:
    model = _Model(run_core_output(), run_rest_output(), run_cover_output(), cost=Decimal(1))
    started = _run(tmp_path, model)  # three analysts and two pack calls spend the whole cap
    assert len(model.pack_caps) == 2
    assert _version(tmp_path, started).cover_message == PLACEHOLDER_BULLETS
    [entry] = _entries(tmp_path, started)
    assert entry.error_type is ErrorType.BUDGET_EXHAUSTED
    assert entry.detail.startswith("Cover message not drafted")
