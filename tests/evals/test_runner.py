"""The eval runner: seeds, week ranges, fresh scopes, run-then-finalise order and the spend cap."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.runs import AgentBudgetRecord, RunRecord, WeekSnapshot
from evals.errors import EvalScopeExistsError, EvalUsageError, HeldoutRefusedError
from evals.outputs import RunOutputs
from evals.runner import (
    EvalExecution,
    EvalRun,
    PlannedRun,
    estimate_cost,
    execute_eval,
    parse_weeks,
    resolve_seed,
    scope_folder,
)

NOW = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)
KEY_WEEKS = tuple(range(1, 11))


def _budget(cost: str | None, calls: int = 1) -> AgentBudgetRecord:
    return AgentBudgetRecord(
        max_budget_usd=Decimal(5),
        cost_usd=None if cost is None else Decimal(cost),
        calls=calls,
        calls_without_cost=1 if cost is None and calls else 0,
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )


def _signal(week: int) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-001",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(work_item_ids=("INT-1",)),
        citations=(WorkItemCitation(work_item_id="INT-1"),),
        week=week,
        level=RiskLevel.HIGH,
        description="A slipping Work Item",
    )


class _FakeWeekRunner:
    """Records each call; a run's cost comes from ``costs[week]`` (None budget if absent)."""

    def __init__(self, costs: dict[int, AgentBudgetRecord] | None = None) -> None:
        self.costs = costs or {}
        self.calls: list[tuple[str, int, Path]] = []

    def run_week(self, *, program_id: str, week: int, runs_dir: Path) -> StartedRun:
        assert runs_dir.is_dir(), "the scope folder exists before its first run"
        self.calls.append(("run", week, runs_dir))
        record = RunRecord(
            run_id=f"{week:02d}-20261201T090000Z",
            program_id=program_id,
            week=week,
            request=None,
            created_at=NOW,
            datasets=(),
            gaps=(),
            source=SourceConfig(module="mcp_delivery_data.server"),
            config_sha256="0" * 64,
            agent_budget=self.costs.get(week),
        )
        snapshot = WeekSnapshot(program_id=program_id, week=week, datasets={}, gaps=())
        folder = runs_dir / program_id / record.run_id
        return StartedRun(
            record=record,
            run_folder=folder,
            snapshot=snapshot,
            report_path=folder / "review" / "run-report.html",
            computed=ComputeResult(signals=(_signal(week),)),
            signals=(_signal(week),),
        )

    def finalise(self, *, run_id: str, program_id: str, runs_dir: Path) -> FinalisedRun:
        week = int(run_id[:2])
        self.calls.append(("finalise", week, runs_dir))
        record = RunRecord(
            run_id=run_id,
            program_id=program_id,
            week=week,
            request=None,
            created_at=NOW,
            datasets=(),
            gaps=(),
            source=SourceConfig(module="mcp_delivery_data.server"),
            config_sha256="0" * 64,
        )
        return FinalisedRun(record=record, final_folder=runs_dir / "final", finalised_at=NOW)


def _execute(
    runner: _FakeWeekRunner, eval_dir: Path, weeks: range = range(1, 4), repeats: int = 1
) -> EvalExecution:
    return execute_eval(
        runner=runner,
        program_id="PRG-ERP",
        seed="dev",
        weeks=weeks,
        repeats=repeats,
        eval_dir=eval_dir,
        cap_usd=Decimal(10),
    )


# --- seeds ---


def test_dev_seed_resolves_to_the_committed_seed_folder() -> None:
    assert resolve_seed("dev", allow_heldout=False, head_is_tagged=lambda: False) == "42"


def test_heldout_needs_the_flag() -> None:
    def never_asked() -> bool:
        raise AssertionError

    with pytest.raises(HeldoutRefusedError, match="needs --allow-heldout"):
        resolve_seed("heldout", allow_heldout=False, head_is_tagged=never_asked)


def test_heldout_runs_only_against_a_tagged_commit() -> None:
    with pytest.raises(HeldoutRefusedError, match="runs only against a tagged commit"):
        resolve_seed("heldout", allow_heldout=True, head_is_tagged=lambda: False)


def test_heldout_on_a_tagged_commit_fails_until_prompt_freeze() -> None:
    with pytest.raises(HeldoutRefusedError, match=r"created only at prompt freeze \(D4"):
        resolve_seed("heldout", allow_heldout=True, head_is_tagged=lambda: True)


def test_unknown_seed_is_a_usage_error() -> None:
    with pytest.raises(EvalUsageError, match="unknown seed"):
        resolve_seed("prod", allow_heldout=False, head_is_tagged=lambda: False)


# --- weeks ---


def test_parses_a_week_range() -> None:
    assert parse_weeks("1-10", KEY_WEEKS) == range(1, 11)
    assert parse_weeks("5-5", KEY_WEEKS) == range(5, 6)


def test_no_week_range_means_every_answer_key_week() -> None:
    assert parse_weeks(None, KEY_WEEKS) == range(1, 11)


@pytest.mark.parametrize("text", ["0-3", "5-2", "x", "3", "1-", "-1-3", "1-11", " 1-3"])
def test_bad_week_ranges_are_usage_errors(text: str) -> None:
    with pytest.raises(EvalUsageError, match="--weeks"):
        parse_weeks(text, KEY_WEEKS)


# --- execution ---


def test_each_week_is_run_then_finalised_in_order(tmp_path: Path) -> None:
    runner = _FakeWeekRunner()

    _execute(runner, tmp_path / "eval")

    scope = tmp_path / "eval" / "dev-r1"
    assert runner.calls == [
        ("run", 1, scope),
        ("finalise", 1, scope),
        ("run", 2, scope),
        ("finalise", 2, scope),
        ("run", 3, scope),
        ("finalise", 3, scope),
    ]


def test_each_repeat_gets_its_own_fresh_scope(tmp_path: Path) -> None:
    runner = _FakeWeekRunner()

    execution = _execute(runner, tmp_path / "eval", weeks=range(2, 3), repeats=2)

    assert [call[2].name for call in runner.calls] == ["dev-r1", "dev-r1", "dev-r2", "dev-r2"]
    assert scope_folder(tmp_path / "eval", "dev", 2) == tmp_path / "eval" / "dev-r2"
    assert [(run.repeat, run.week, run.run_id) for run in execution.runs] == [
        (1, 2, "02-20261201T090000Z"),
        (2, 2, "02-20261201T090000Z"),
    ]
    assert execution.scopes == ("dev-r1", "dev-r2")


def test_an_existing_scope_is_refused_before_anything_runs(tmp_path: Path) -> None:
    (tmp_path / "eval" / "dev-r2").mkdir(parents=True)
    runner = _FakeWeekRunner()

    with pytest.raises(EvalScopeExistsError, match="dev-r2"):
        _execute(runner, tmp_path / "eval", repeats=2)
    assert runner.calls == []
    assert not (tmp_path / "eval" / "dev-r1").exists()


def test_runs_keep_their_signals_and_costs(tmp_path: Path) -> None:
    runner = _FakeWeekRunner({2: _budget("1.25")})

    execution = execute_eval(
        runner=runner,
        program_id="PRG-ERP",
        seed="dev",
        weeks=range(1, 3),
        repeats=1,
        eval_dir=tmp_path,
        cap_usd=Decimal(10),
    )

    assert [run.cost_usd for run in execution.runs] == [Decimal(0), Decimal("1.25")]
    assert [run.agent_calls for run in execution.runs] == [0, 1]
    assert [run.signals[0].week for run in execution.runs] == [1, 2]
    assert execution.spent_usd == Decimal("1.25")
    assert execution.shortfall == ()
    assert not execution.cap_reached


def test_the_eval_stops_at_the_spend_cap_and_lists_the_shortfall(tmp_path: Path) -> None:
    runner = _FakeWeekRunner({1: _budget("4"), 2: _budget("6"), 3: _budget("1")})

    execution = execute_eval(
        runner=runner,
        program_id="PRG-ERP",
        seed="dev",
        weeks=range(1, 4),
        repeats=2,
        eval_dir=tmp_path,
        cap_usd=Decimal(10),
    )

    assert [(run.repeat, run.week) for run in execution.runs] == [(1, 1), (1, 2)]
    assert ("finalise", 2, tmp_path / "dev-r1") in runner.calls
    assert execution.cap_reached
    assert execution.spent_usd == Decimal(10)
    assert execution.shortfall == (
        PlannedRun(repeat=1, week=3),
        PlannedRun(repeat=2, week=1),
        PlannedRun(repeat=2, week=2),
        PlannedRun(repeat=2, week=3),
    )
    assert not (tmp_path / "dev-r2").exists()


def test_a_run_that_would_pass_the_cap_does_not_start(tmp_path: Path) -> None:
    # Two runs of 8 spend 16; a third like the costliest so far would reach 24, over 20.
    runner = _FakeWeekRunner({1: _budget("8"), 2: _budget("8"), 3: _budget("8")})

    execution = execute_eval(
        runner=runner,
        program_id="PRG-ERP",
        seed="dev",
        weeks=range(1, 4),
        repeats=1,
        eval_dir=tmp_path,
        cap_usd=Decimal(20),
    )

    assert [run.week for run in execution.runs] == [1, 2]
    assert execution.spent_usd == Decimal(16)
    assert execution.cap_reached
    assert execution.shortfall == (PlannedRun(repeat=1, week=3),)


def test_unknown_cost_counts_as_reaching_the_cap(tmp_path: Path) -> None:
    runner = _FakeWeekRunner({1: _budget(None)})

    execution = execute_eval(
        runner=runner,
        program_id="PRG-ERP",
        seed="dev",
        weeks=range(1, 3),
        repeats=1,
        eval_dir=tmp_path,
        cap_usd=Decimal(10),
    )

    assert execution.cap_reached
    assert execution.spend_unknown
    assert [run.cost_usd for run in execution.runs] == [None]
    assert execution.shortfall == (PlannedRun(repeat=1, week=2),)


def test_a_budget_without_calls_costs_nothing(tmp_path: Path) -> None:
    runner = _FakeWeekRunner({1: _budget(None, calls=0)})

    execution = execute_eval(
        runner=runner,
        program_id="PRG-ERP",
        seed="dev",
        weeks=range(1, 2),
        repeats=1,
        eval_dir=tmp_path,
        cap_usd=Decimal(10),
    )

    assert not execution.cap_reached
    assert execution.runs[0].cost_usd == Decimal(0)


# --- cost estimate ---


def _measured(cost: str | None, calls: int = 2) -> EvalRun:
    return EvalRun(
        repeat=1,
        week=1,
        run_id="01-20261201T090000Z",
        cost_usd=None if cost is None else Decimal(cost),
        agent_calls=calls,
        signals=(),
    )


def test_estimate_uses_the_mean_measured_cost_per_week_run() -> None:
    measured = [_measured("1.00"), _measured("2.00"), _measured(None), _measured("0", calls=0)]

    estimate = estimate_cost(measured, planned_runs=10, cap_usd=Decimal(20))

    assert estimate.measured_runs == 2
    assert estimate.mean_usd == Decimal("1.5")
    assert estimate.estimate_usd == Decimal(15)
    assert estimate.cap_usd == Decimal(20)


def test_without_measured_runs_there_is_no_estimate() -> None:
    estimate = estimate_cost([_measured(None)], planned_runs=10, cap_usd=Decimal(20))

    assert (estimate.measured_runs, estimate.mean_usd, estimate.estimate_usd) == (0, None, None)


class _MergingRunner(_FakeWeekRunner):
    """Its runs hold one code Signal and, after the merge, an analyst's Signal as well."""

    def run_week(self, *, program_id: str, week: int, runs_dir: Path) -> StartedRun:
        started = super().run_week(program_id=program_id, week=week, runs_dir=runs_dir)
        code = _signal(week)
        analyst = code.model_copy(
            update={"signal_id": f"SIG-{week:03d}-002", "description": "An analyst's Risk"}
        )
        return replace(started, computed=ComputeResult(signals=(code,)), signals=(code, analyst))


def test_the_eval_scores_the_runs_merged_signals_not_only_codes(tmp_path: Path) -> None:
    execution = _execute(_MergingRunner(), tmp_path / "eval", weeks=range(1, 2))
    [run] = execution.runs
    assert [s.signal_id for s in run.signals] == ["SIG-001-001", "SIG-001-002"]


def test_each_run_is_captured_right_after_it_ran(tmp_path: Path) -> None:
    seen: list[int] = []

    def capture(started: StartedRun) -> RunOutputs:
        seen.append(started.snapshot.week)
        return RunOutputs(analysts_ran=False, reported_injections=(f"TR-0{started.snapshot.week}",))

    execution = execute_eval(
        runner=_FakeWeekRunner(),
        program_id="PRG-ERP",
        seed="dev",
        weeks=range(1, 3),
        repeats=1,
        eval_dir=tmp_path,
        cap_usd=Decimal(10),
        capture=capture,
    )

    assert seen == [1, 2]
    assert [run.outputs for run in execution.runs] == [
        RunOutputs(reported_injections=("TR-01",)),
        RunOutputs(reported_injections=("TR-02",)),
    ]


def test_without_capture_a_run_has_no_outputs(tmp_path: Path) -> None:
    execution = _execute(_FakeWeekRunner(), tmp_path, weeks=range(1, 2))
    assert execution.runs[0].outputs is None


def test_a_run_stored_before_outputs_existed_still_loads() -> None:
    stored = {
        "repeat": 1,
        "week": 3,
        "run_id": "03-20261201T090000Z",
        "cost_usd": "0",
        "agent_calls": 0,
        "signals": [],
    }
    assert EvalRun.model_validate(stored).outputs is None
