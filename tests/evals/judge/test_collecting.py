"""Examples come from real agent output only: paid dev evals and drafts of runs with agent calls."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

from sample_steerco_pack import sample_pack

from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters import run_store_files
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.runs import AgentBudgetRecord, RunRecord
from evals.judge import collecting
from evals.judge.cli import JudgeCli, collect_examples
from evals.judge.collecting import eval_candidates, pack_candidates
from evals.judge.examples import JudgeStore
from evals.judge.items import JudgeItem
from evals.judge.rubrics import RubricId
from evals.outputs import RunOutputs
from evals.result import EvalResult

Factory = Callable[..., EvalResult]
ITEM = JudgeItem(rubric=RubricId.RISK_DESCRIPTION, text="A Risk", part="risk", location="x")


def _with_items(result: EvalResult) -> EvalResult:
    runs = tuple(
        run.model_copy(update={"outputs": RunOutputs(judge_items=(ITEM,))})
        for run in result.execution.runs[:1]
    )
    return result.model_copy(
        update={"execution": result.execution.model_copy(update={"runs": runs})}
    )


def test_only_paid_dev_evals_give_examples(make_result: Factory) -> None:
    paid = _with_items(make_result("eval-2", code_only=False))
    code_only = _with_items(make_result("eval-1"))
    heldout = _with_items(make_result("eval-3", code_only=False, seed="heldout"))

    [example] = eval_candidates([paid, code_only, heldout, make_result("eval-4", code_only=False)])

    assert example.item == ITEM
    assert example.source == "eval-2, repeat 1, week 1"


def _record(run_id: str, calls: int | None) -> RunRecord:
    budget = None
    if calls is not None:
        budget = AgentBudgetRecord(
            max_budget_usd=Decimal(5),
            cost_usd=Decimal(1),
            calls=calls,
            calls_without_cost=0,
            input_tokens=1,
            output_tokens=1,
            total_tokens=2,
        )
    return RunRecord(
        run_id=run_id,
        program_id="PRG-ERP",
        week=7,
        request=None,
        created_at=datetime(2026, 12, 1, tzinfo=UTC),
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
        agent_budget=budget,
    )


def _pack_run(runs_dir: Path, run_id: str, calls: int | None) -> None:
    store = FileRunStore(runs_dir)
    record = _record(run_id, calls)
    folder = store.create_run(record)
    version = PackVersion(version=1, pack=sample_pack(), notes=())
    path = folder / "review" / "pack" / "steerco-pack-v1.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(version.model_dump_json(), encoding="utf-8")


def test_pack_drafts_count_only_for_runs_with_agent_calls(tmp_path: Path) -> None:
    _pack_run(tmp_path, "07-a", 3)
    _pack_run(tmp_path, "07-b", 0)
    _pack_run(tmp_path, "07-c", None)

    found = pack_candidates(tmp_path)

    assert {example.source for example in found} == {"run 07-a, SteerCo Pack version 1"}
    assert {example.item.rubric for example in found} == {RubricId.STEERCO_PACK_TONE}


def test_demo_runs_hold_canned_output_and_are_never_read(tmp_path: Path) -> None:
    _pack_run(tmp_path / "demo", "07-a", 3)

    assert pack_candidates(tmp_path) == ()
    assert pack_candidates(tmp_path / "demo") == ()


def test_an_unreadable_draft_is_skipped_and_no_runs_folder_is_fine(tmp_path: Path) -> None:
    _pack_run(tmp_path, "07-a", 3)
    draft = tmp_path / "PRG-ERP" / "07-a" / "review" / "pack" / "steerco-pack-v1.json"
    draft.write_text("{", encoding="utf-8")

    assert pack_candidates(tmp_path) == ()
    assert pack_candidates(tmp_path / "none") == ()


def test_the_file_names_are_those_of_the_run_store() -> None:
    name = run_store_files.PACK_VERSION_NAME.format(version=1)
    folder = f"{run_store_files.REVIEW_FOLDER}/{run_store_files.PACK_FOLDER}"
    assert f"{folder}/{name}.json" == collecting.FIRST_DRAFT
    assert collecting.RUN_RECORD == run_store_files.RUN_RECORD_FILE


def test_collect_takes_a_stored_pack_draft_without_any_eval(tmp_path: Path) -> None:
    _pack_run(tmp_path / "runs", "07-a", 3)
    store = JudgeStore(tmp_path / "judge")

    collect_examples(JudgeCli(store=store), tmp_path / "no-evals", tmp_path / "runs")

    found = store.load().examples
    assert {example.item.rubric for example in found} == {RubricId.STEERCO_PACK_TONE}
