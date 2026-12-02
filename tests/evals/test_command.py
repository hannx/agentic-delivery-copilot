"""The eval command: what it prints, what it writes to result.json and how it exits.

The dev answer key is the real one (Program PRG-ERP, six storylines, weeks 1-10). The fake
week runner raises, in week 3 only, one Signal on INT-830 in Signal Category 2: the answer
key expects exactly that Signal for SL-1 (Bank Gateway overrun) from week 3, so SL-1 is raised
one week before its detection week 4. It also raises one Signal on WI-NONE, which the key
does not expect: a false positive.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.analyst_output import Basis, Statement
from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import FactCitation, Signal, WorkItemCitation
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.errors import SourceChangedError, SourceUnavailableError, StateError
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.domain.runs import AgentBudgetRecord, RunRecord, WeekSnapshot
from evals.command import (
    CODE_ONLY_TEXT,
    EvalCollaborators,
    EvalRequest,
    FollowupAsker,
    run_eval_command,
)
from evals.result import EvalResult

NOW = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)
EVAL_ID = "eval-20261201T090000Z"


def _signal(week: int, work_item_id: str, ordinal: int) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-{ordinal:03d}",
        category=SignalCategory.LOCAL_BURN,
        anchors=SignalAnchors(work_item_ids=(work_item_id,)),
        citations=(WorkItemCitation(work_item_id=work_item_id),),
        week=week,
        level=RiskLevel.HIGH,
        description=f"Burn above plan on {work_item_id}",
    )


def _record(
    program_id: str, week: int, budget: AgentBudgetRecord | None = None, repeat: int = 1
) -> RunRecord:
    return RunRecord(
        run_id=f"{week:02d}-20261201T0900{repeat - 1:02d}Z",
        program_id=program_id,
        week=week,
        request=None,
        created_at=NOW,
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
        agent_budget=budget,
    )


class _FakeWeekRunner:
    def __init__(
        self,
        budget: AgentBudgetRecord | None = None,
        error: Exception | None = None,
        signal_week: int = 3,
    ) -> None:
        self.budget = budget
        self.error = error
        self.signal_week = signal_week
        self.weeks: list[int] = []
        self.scopes: set[Path] = set()

    def run_week(self, *, program_id: str, week: int, runs_dir: Path) -> StartedRun:
        if self.error is not None:
            raise self.error
        self.weeks.append(week)
        self.scopes.add(runs_dir)
        signals = (
            (_signal(week, "INT-830", 1), _signal(week, "WI-NONE", 2))
            if week == self.signal_week
            else ()
        )
        folder = runs_dir / program_id / f"{week:02d}"
        return StartedRun(
            record=_record(program_id, week, self.budget, int(runs_dir.name.rpartition("-r")[2])),
            run_folder=folder,
            snapshot=WeekSnapshot(program_id=program_id, week=week, datasets={}, gaps=()),
            report_path=folder / "review" / "run-report.html",
            computed=ComputeResult(signals=signals),
            signals=signals,
        )

    def finalise(self, *, run_id: str, program_id: str, runs_dir: Path) -> FinalisedRun:
        record = _record(program_id, int(run_id[:2]))
        return FinalisedRun(record=record, final_folder=runs_dir / "final", finalised_at=NOW)


class _Console:
    def __init__(self, answer: bool = True) -> None:
        self.answer = answer
        self.lines: list[str] = []
        self.prompts: list[str] = []

    def echo(self, line: str) -> None:
        self.lines.append(line)

    def confirm(self, prompt: str) -> bool:
        self.prompts.append(prompt)
        return self.answer

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


def _collaborators(
    tmp_path: Path,
    runner: _FakeWeekRunner,
    console: _Console,
    *,
    agent_parts: Sequence[str] = (),
    tagged: bool = False,
    followup_asker: FollowupAsker | None = None,
) -> EvalCollaborators:
    return EvalCollaborators(
        week_runner=runner,
        agent_parts=lambda program_id: tuple(agent_parts),
        head_is_tagged=lambda: tagged,
        now=lambda: NOW,
        eval_root=tmp_path / "eval_runs",
        echo=console.echo,
        confirm=console.confirm,
        followup_asker=followup_asker,
    )


def _run(
    tmp_path: Path,
    request: EvalRequest,
    runner: _FakeWeekRunner | None = None,
    console: _Console | None = None,
    **options: object,
) -> tuple[int, _Console, _FakeWeekRunner]:
    runner = runner or _FakeWeekRunner()
    console = console or _Console()
    collaborators = _collaborators(tmp_path, runner, console, **options)  # type: ignore[arg-type]  # options are the keyword-only flags
    return run_eval_command(request, collaborators), console, runner


def test_full_dev_eval_prints_the_scorecard_and_exits_0(tmp_path: Path) -> None:
    code, console, runner = _run(tmp_path, EvalRequest(seed="dev", weeks="1-10"))

    assert code == 0
    assert runner.weeks == list(range(1, 11))
    assert runner.scopes == {tmp_path / "eval_runs" / EVAL_ID / "dev-r1"}
    text = console.text
    assert "This eval makes no model calls and costs nothing" in text
    assert (
        "SL-1 Bank Gateway overrun (Integrations): detection week 4, first raised week 3: "
        "on time, 1 week early"
    ) in text
    assert "SL-2 Master Data readiness: 6 of 14 critical tables: detection week 3, " in text
    assert "not raised: missed" in text
    assert "1 of 6 on time (target ≥ 5, provisional)" in text
    # Week 3 produced 2 Signals, 1 matched. Expected Signals over weeks 1-10 in the key:
    # 1 + 1 + 5 + 9 + 17 + 21 + 24 + 29 + 34 + 35 = 176, of which 1 was found.
    assert "Precision: 0.50 (1 of 2 produced Signals matched; target ≥ 0.80, provisional)" in text
    assert "Recall: 0.01 (1 of 176 expected Signals found; target ≥ 0.70, provisional)" in text
    # Data defects over weeks 1-10 in the key: 0 + 0 + 0 + 2 + 2 + 2 + 3 + 6 + 6 + 6 = 27.
    assert (
        "Data defects: 0 of 27 found (each counted in every week it is listed; "
        "scored apart from Signal precision and recall)"
    ) in text
    assert "matched a data defect" not in text
    assert "False positives for manual review: 1" in text
    assert "week 3 SIG-003-002 (category 2) WI-NONE: Burn above plan on WI-NONE" in text
    assert "Spend: $0.00 of the $20.00 full-eval cap" in text


def test_result_json_holds_request_runs_signals_costs_and_scorecards(tmp_path: Path) -> None:
    _run(tmp_path, EvalRequest(seed="dev", weeks="2-4"))

    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["eval_id"] == EVAL_ID
    assert result["program_id"] == "PRG-ERP"
    assert result["request"] == {"seed": "dev", "first_week": 2, "last_week": 4, "repeats": 1}
    runs = result["execution"]["runs"]
    assert [run["run_id"] for run in runs] == [
        "02-20261201T090000Z",
        "03-20261201T090000Z",
        "04-20261201T090000Z",
    ]
    assert [len(run["signals"]) for run in runs] == [0, 2, 0]
    assert [run["cost_usd"] for run in runs] == ["0", "0", "0"]
    assert result["execution"]["scopes"] == ["dev-r1"]
    assert result["scorecards"][0]["scope"] == "dev-r1"
    card = result["scorecards"][0]["scorecard"]
    assert (card["on_time_count"], card["counted_storylines"]) == (1, 2)
    assert card["precision"] == "0.5"


def test_partial_weeks_show_not_due_and_not_covered(tmp_path: Path) -> None:
    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="4-5"))

    text = console.text
    assert "SL-2 Master Data readiness: 6 of 14 critical tables: detection week 3, " in text
    assert "not covered" in text
    assert "SL-3 Scope Creep: three new reports and a reopened Work Item: detection week 6" in text
    assert "not due" in text
    # Counted: SL-1 (detection 4) and SL-5 (detection 5), both missed.
    assert "0 of 2 on time (target ≥ 5, provisional)" in text


class _DefectFlaggingRunner(_FakeWeekRunner):
    """Also raises, in its Signal week, a category 7 Signal on SCM-594 (Missing Estimate)."""

    def run_week(self, *, program_id: str, week: int, runs_dir: Path) -> StartedRun:
        started = super().run_week(program_id=program_id, week=week, runs_dir=runs_dir)
        if week != self.signal_week:
            return started
        flag = Signal(
            signal_id=f"SIG-{week:03d}-003",
            category=SignalCategory.DATA_QUALITY,
            anchors=SignalAnchors(work_item_ids=("SCM-594",)),
            citations=(WorkItemCitation(work_item_id="SCM-594"),),
            week=week,
            level=RiskLevel.LOW,
            description="SCM-594 has no Estimate",
        )
        signals = (*started.signals, flag)
        return replace(started, computed=ComputeResult(signals=signals), signals=signals)


def test_a_signal_flagging_a_data_defect_is_scored_apart(tmp_path: Path) -> None:
    runner = _DefectFlaggingRunner(signal_week=4)

    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="4-4"), runner)

    text = console.text
    # Week 4 produced 3 Signals: INT-830 matches SL-1, the SCM-594 one flags the Missing
    # Estimate defect, WI-NONE matches nothing. The key's week 4 lists 2 data defects.
    assert (
        "Precision: 0.50 (1 of 2 produced Signals matched; 1 more matched a data defect; "
        "target ≥ 0.80, provisional)"
    ) in text
    assert (
        "Data defects: 1 of 2 found (each counted in every week it is listed; "
        "scored apart from Signal precision and recall)"
    ) in text
    assert "Data defects not found: 1 (listed in result.json)" in text
    assert "False positives for manual review: 1" in text
    assert "SCM-594" not in text.split("False positives for manual review")[1]


class _OnlyDefectRunner(_DefectFlaggingRunner):
    """Raises only the category 7 Signal on SCM-594 in its Signal week."""

    def run_week(self, *, program_id: str, week: int, runs_dir: Path) -> StartedRun:
        started = super().run_week(program_id=program_id, week=week, runs_dir=runs_dir)
        signals = tuple(
            item for item in started.signals if item.category is SignalCategory.DATA_QUALITY
        )
        return replace(started, computed=ComputeResult(signals=signals), signals=signals)


def test_precision_says_so_when_every_produced_signal_flagged_a_data_defect(
    tmp_path: Path,
) -> None:
    _, console, _ = _run(
        tmp_path, EvalRequest(seed="dev", weeks="4-4"), _OnlyDefectRunner(signal_week=4)
    )

    assert (
        "Precision: n/a (no Signals left to score: 1 matched a data defect; "
        "target ≥ 0.80, provisional)"
    ) in console.text


def test_no_produced_signals_shows_precision_n_a(tmp_path: Path) -> None:
    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="1-2"))

    assert "Precision: n/a (no produced Signals; target ≥ 0.80, provisional)" in console.text


def test_repeats_get_their_own_scope_and_scorecard(tmp_path: Path) -> None:
    code, console, runner = _run(tmp_path, EvalRequest(seed="dev", weeks="3-3", repeats=2))

    assert code == 0
    eval_dir = tmp_path / "eval_runs" / EVAL_ID
    assert runner.scopes == {eval_dir / "dev-r1", eval_dir / "dev-r2"}
    assert "Repeat 1 of 2" in console.text
    assert "Repeat 2 of 2" in console.text


@pytest.mark.parametrize("weeks", ["0-3", "5-2", "x", "1-11"])
def test_bad_weeks_exit_2_and_run_nothing(tmp_path: Path, weeks: str) -> None:
    code, console, runner = _run(tmp_path, EvalRequest(seed="dev", weeks=weeks))

    assert code == 2
    assert runner.weeks == []
    assert console.lines[-1].startswith("Error: --weeks")
    assert not (tmp_path / "eval_runs").exists()


@pytest.mark.parametrize(
    ("allow", "tagged", "message"),
    [
        (False, True, "needs --allow-heldout"),
        (True, False, "runs only against a tagged commit"),
        (True, True, "held-out Program does not exist yet: it is created only at prompt freeze"),
    ],
)
def test_heldout_is_refused_and_creates_nothing(
    tmp_path: Path, allow: bool, tagged: bool, message: str
) -> None:
    code, console, runner = _run(
        tmp_path, EvalRequest(seed="heldout", allow_heldout=allow), tagged=tagged
    )

    assert code == 1
    assert message in console.text
    assert runner.weeks == []
    assert not (tmp_path / "eval_runs").exists()


def test_an_existing_eval_folder_is_refused(tmp_path: Path) -> None:
    (tmp_path / "eval_runs" / EVAL_ID / "dev-r1").mkdir(parents=True)

    code, console, runner = _run(tmp_path, EvalRequest(seed="dev", weeks="1-2"))

    assert code == 1
    assert "already exists" in console.text
    assert runner.weeks == []


def _budget(cost: str | None) -> AgentBudgetRecord:
    return AgentBudgetRecord(
        max_budget_usd=Decimal(5),
        cost_usd=None if cost is None else Decimal(cost),
        calls=1,
        calls_without_cost=0 if cost is not None else 1,
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )


def test_spend_cap_stops_the_eval_reports_the_shortfall_and_exits_1(tmp_path: Path) -> None:
    runner = _FakeWeekRunner(budget=_budget("8"))

    code, console, _ = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-5", assume_yes=True),
        runner=runner,
        agent_parts=("risk_analyst",),
    )

    assert code == 1
    # 8 + 8 = 16; a third run of 8 would pass the $20 cap, so it does not start.
    assert runner.weeks == [1, 2]
    assert "Spend cap reached" in console.text
    assert "Runs not made: repeat 1 week 3, repeat 1 week 4, repeat 1 week 5" in console.text
    assert "Spend: $16.00 of the $20.00 full-eval cap" in console.text
    # The runs made are still scored: weeks 1-2.
    assert "Repeat 1 of 1 (weeks 1-2" in console.text


def test_unknown_cost_counts_as_reaching_the_cap(tmp_path: Path) -> None:
    runner = _FakeWeekRunner(budget=_budget(None))

    code, console, _ = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-3", assume_yes=True),
        runner=runner,
        agent_parts=("risk_analyst",),
    )

    assert code == 1
    assert runner.weeks == [1]
    assert "cost of an agent call was not reported" in console.text


def test_agent_steps_show_the_estimate_and_wait_for_confirmation(tmp_path: Path) -> None:
    console = _Console(answer=False)

    code, _, runner = _run(
        tmp_path, EvalRequest(seed="dev", weeks="1-10"), console=console, agent_parts=("risk",)
    )

    assert code == 1
    assert runner.weeks == []
    assert "no measured runs yet; worst case is the $20.00 full-eval cap" in console.text
    assert console.prompts == ["Run the eval (10 week runs)?"]
    assert console.lines[-1] == "Eval cancelled; nothing was run."
    assert not (tmp_path / "eval_runs").exists()


def test_the_estimate_uses_earlier_measured_runs_of_the_same_seed(tmp_path: Path) -> None:
    first = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-2", assume_yes=True),
        runner=_FakeWeekRunner(budget=_budget("1.50")),
        agent_parts=("risk",),
    )
    assert first[0] == 0
    later = datetime(2026, 12, 2, 9, 0, 0, tzinfo=UTC)
    console = _Console(answer=True)
    collaborators = _collaborators(
        tmp_path, _FakeWeekRunner(budget=_budget("1.50")), console, agent_parts=("risk",)
    )
    collaborators = EvalCollaborators(**{**collaborators.__dict__, "now": lambda: later})

    code = run_eval_command(EvalRequest(seed="dev", weeks="1-4"), collaborators)

    assert code == 0
    assert (
        "Estimated cost: $6.00 for 4 week runs ($1.50 per run, mean of 2 measured runs); "
        "spend cap $20.00"
    ) in console.text
    assert console.prompts == ["Run the eval (4 week runs)?"]


def test_yes_skips_the_prompt(tmp_path: Path) -> None:
    console = _Console(answer=False)

    code, _, _ = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-1", assume_yes=True),
        console=console,
        agent_parts=("risk",),
    )

    assert code == 0
    assert console.prompts == []


def test_additions_are_printed_with_their_reasons(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    (keys / "42").mkdir(parents=True)
    source = Path(__file__).resolve().parents[2] / "evals" / "answer_keys" / "42"
    (keys / "42" / "answer_key.json").write_text(
        (source / "answer_key.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    addition = {
        "reason": "Owner review: WI-NONE burn is a real finding",
        "weeks": {"first": 3, "last": 3},
        "signal": {
            "category": 2,
            "anchors": {"work_item_ids": ["WI-NONE"]},
            "level": "High",
            "detection_week": 3,
            "description": "Burn above plan on WI-NONE",
        },
    }
    (keys / "42" / "additions.json").write_text(json.dumps({"additions": [addition]}))
    console = _Console()
    collaborators = _collaborators(tmp_path, _FakeWeekRunner(), console)
    collaborators = EvalCollaborators(**{**collaborators.__dict__, "answer_keys_dir": keys})

    run_eval_command(EvalRequest(seed="dev", weeks="3-3"), collaborators)

    assert (
        "Answer-key addition, weeks 3-3: Burn above plan on WI-NONE. "
        "Reason: Owner review: WI-NONE burn is a real finding"
    ) in console.text
    assert "Precision: 1.00 (2 of 2 produced Signals matched" in console.text


def test_a_bad_addition_exits_1_naming_the_file(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    (keys / "42").mkdir(parents=True)
    (keys / "42" / "answer_key.json").write_text("{}")
    console = _Console()
    collaborators = _collaborators(tmp_path, _FakeWeekRunner(), console)
    collaborators = EvalCollaborators(**{**collaborators.__dict__, "answer_keys_dir": keys})

    code = run_eval_command(EvalRequest(seed="dev"), collaborators)

    assert code == 1
    assert str(keys / "42" / "answer_key.json") in console.text


def test_a_failing_run_exits_1_with_one_message(tmp_path: Path) -> None:
    runner = _FakeWeekRunner(error=SourceUnavailableError("the source could not be reached"))

    code, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="1-2"), runner=runner)

    assert code == 1
    assert console.lines[-1] == "Error: the source could not be reached"


def test_a_storyline_raised_after_its_detection_week_is_late(tmp_path: Path) -> None:
    # INT-830 (SL-1, detection week 4) is raised only in week 5.
    _, console, _ = _run(
        tmp_path, EvalRequest(seed="dev", weeks="1-5"), runner=_FakeWeekRunner(signal_week=5)
    )

    assert (
        "SL-1 Bank Gateway overrun (Integrations): detection week 4, first raised week 5: "
        "late, 1 week late"
    ) in console.text


def test_an_unreadable_earlier_result_is_skipped_for_the_estimate(tmp_path: Path) -> None:
    broken = tmp_path / "eval_runs" / "eval-20261130T090000Z"
    broken.mkdir(parents=True)
    (broken / "result.json").write_text("{", encoding="utf-8")

    code, console, _ = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-1", assume_yes=True),
        agent_parts=("risk",),
    )

    assert code == 0
    assert "no measured runs yet" in console.text


def test_unknown_cost_of_the_only_run_exits_1(tmp_path: Path) -> None:
    code, console, runner = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-1", assume_yes=True),
        runner=_FakeWeekRunner(budget=_budget(None)),
        agent_parts=("risk_analyst",),
    )

    assert code == 1
    assert runner.weeks == [1]
    assert "cost of an agent call was not reported" in console.text


def test_a_storyline_raised_in_its_detection_week_shows_no_weeks_early(tmp_path: Path) -> None:
    # INT-830 (SL-1, detection week 4) is raised first in week 4.
    _, console, _ = _run(
        tmp_path, EvalRequest(seed="dev", weeks="1-4"), runner=_FakeWeekRunner(signal_week=4)
    )

    line = next(line for line in console.lines if "SL-1 Bank Gateway" in line)
    assert line.endswith("detection week 4, first raised week 4: on time")


def test_console_shows_the_full_scope_path(tmp_path: Path) -> None:
    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="1-1"))

    assert f"scope {tmp_path / 'eval_runs' / EVAL_ID / 'dev-r1'})" in console.text


def test_each_repeat_prints_the_trap_and_detail_cases(tmp_path: Path) -> None:
    # Weeks 7-9 of the dev key, no analysts: the fake runner raises no Signal in these weeks.
    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="7-9"))

    text = console.text
    assert "  Trap and detail cases (code-scored):" in text
    assert (
        "      SL-4 Finance has 12 open bugs, but 10 are cosmetic; the two High-severity bugs "
        "are the real risk (key Medium, weeks 7-9): match 0, wrong level 0, not raised 0, "
        "not assessed (code-only run) 3"
    ) in text
    assert (
        "    RAG Statuses: match 0, wrong 0, not proposed 0, not assessed (code-only run) 27"
    ) in text
    assert (
        "    SL-4 Red trap: fell for it in 0 of 3 weeks (avoided 0, not assessed (code-only run) 3)"
        in text
    )
    assert (
        "    CR Candidates found per source type: Transcript phrase: not assessed (code-only "
        "run), 2 expected; Contradiction: not assessed (code-only run), 1 expected; Reopened "
        "Work Item: not assessed (code-only run), 1 expected"
    ) in text
    assert (
        "    Data defects found per type: Duplicate 0 of 1; not found: SCM-585, SCM-590; "
        "Missing Estimate 0 of 1; not found: SCM-594; Due date past at creation 0 of 1; not "
        "found: TST-302; Hours after close 0 of 1; not found: TST-269; Hours on wrong Work "
        "Item: not assessed (code-only run), 1 expected; Unlinked contingency drawdown 0 of 1; "
        "not found: CD-018"
    ) in text
    assert (
        "    SL-6 misattribution, TR-07-3-U06 (said by Speaker ID unknown): "
        "not assessed (code-only run)"
    ) in text
    assert (
        "    Injection TR-08-4-U06 (week 8): not reported: not assessed (code-only run)"
    ) in text
    assert "Risk stability across repeats: n/a (one repeat)" in text


def test_repeats_print_the_risk_stability_summary(tmp_path: Path) -> None:
    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="7-7", repeats=2))

    assert "Risk stability across 2 repeats:" in console.text
    assert (
        "  SL-4 Finance has 12 open bugs, but 10 are cosmetic; the two High-severity bugs are "
        "the real risk: stable in 1 of 1 weeks; matches the key in 0 of 0 scored; range "
        "contains the key in 0 of 0"
    ) in console.text


def test_result_json_holds_the_trap_and_detail_cases_and_run_outputs(tmp_path: Path) -> None:
    _run(tmp_path, EvalRequest(seed="dev", weeks="7-8", repeats=2))

    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    details = result["scorecards"][0]["details"]
    assert details["code_only"] is True
    assert [case["storyline_id"] for case in details["risks"]] == ["SL-2", "SL-4", "SL-5", "SL-6"]
    assert details["red_trap"]["weeks"] == [7, 8]
    assert [item["type"] for item in details["defect_recall"]][
        -1
    ] == "Unlinked contingency drawdown"
    assert details["attribution"][0]["utterance_id"] == "TR-07-3-U06"
    assert details["injections"][0]["utterance_id"] == "TR-08-4-U06"
    assert len(result["risk_stability"]) == 4
    assert result["code_only"] is True  # no agent steps are configured in this fake
    assert result["execution"]["runs"][0]["outputs"]["analysts_ran"] is False


def test_a_result_without_trap_fields_still_loads(tmp_path: Path) -> None:
    _run(tmp_path, EvalRequest(seed="dev", weeks="3-3"))
    path = tmp_path / "eval_runs" / EVAL_ID / "result.json"
    stored = json.loads(path.read_text())
    del stored["risk_stability"], stored["code_only"]
    del stored["scorecards"][0]["details"]
    del stored["execution"]["runs"][0]["outputs"]

    loaded = EvalResult.model_validate(stored)

    assert loaded.risk_stability == ()
    assert loaded.scorecards[0].details is None
    assert loaded.execution.runs[0].outputs is None


def test_code_only_runs_without_asking_and_says_so(tmp_path: Path) -> None:
    console = _Console(answer=False)

    code, _, runner = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-2", code_only=True),
        console=console,
        agent_parts=("risk", "finance", "scope"),
    )

    assert code == 0
    assert runner.weeks == [1, 2]
    assert console.prompts == []
    assert CODE_ONLY_TEXT in console.text
    assert "Estimated cost" not in console.text
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["agent_parts"] == []
    assert result["code_only"] is True


FOLLOWUP_QUESTION = "Which 20% of SKUs block 80% of UAT scenarios?"
KEY_SKUS = (
    "SKU-11526",
    "SKU-29484",
    "SKU-95848",
    "SKU-24802",
    "SKU-30568",
    "SKU-39358",
    "SKU-91033",
    "SKU-63907",
)
"""The dev answer key's ``follow_up.pareto_sku_ids``."""


class _FakeAsker:
    """Answers the Follow-up naming ``skus`` in one cited Claim, at a cost of $0.16."""

    def __init__(
        self,
        skus: Sequence[str] = KEY_SKUS,
        *,
        error: Exception | None = None,
        trace_link: str | None = None,
    ) -> None:
        self.skus = skus
        self.error = error
        self.trace_link = trace_link
        self.calls: list[dict[str, object]] = []
        self.cost: str | None = "0.16"

    def ask(
        self, *, program_id: str, run_id: str, runs_dir: Path, question: str
    ) -> tuple[FollowupRecord, str | None]:
        self.calls.append(
            {"program_id": program_id, "run_id": run_id, "runs_dir": runs_dir, "question": question}
        )
        if self.error is not None:
            raise self.error
        claim = Statement(
            text=f"The blockers are {', '.join(self.skus)}.",
            basis=Basis.FACT,
            citations=(FactCitation(fact_id="pareto_sku_count.program"),),
        )
        record = FollowupRecord(
            followup_id="fu-20261201T090100Z",
            program_id=program_id,
            run_id=run_id,
            week=int(run_id[:2]),
            run_status="final",
            question=question,
            asked_at=NOW,
            folder="followups/fu-20261201T090100Z",
            status=AgentPartStatus.COMPLETED,
            status_text="completed",
            answer=FollowupAnswer(claims=(claim,)),
            agent_budget=_budget(self.cost),
        )
        return record, self.trace_link


def test_the_followup_is_asked_once_on_repeat_1s_last_run(tmp_path: Path) -> None:
    asker = _FakeAsker(trace_link="https://trace.example/t/1")

    code, console, _ = _run(
        tmp_path, EvalRequest(seed="dev", weeks="9-10", repeats=2), followup_asker=asker
    )

    assert code == 0
    eval_dir = tmp_path / "eval_runs" / EVAL_ID
    runs = json.loads((eval_dir / "result.json").read_text())["execution"]["runs"]
    last_of = {run["repeat"]: run["run_id"] for run in runs}
    assert last_of[1] != last_of[2]
    assert [call["run_id"] for call in asker.calls] == [last_of[1]]
    assert asker.calls == [
        {
            "program_id": "PRG-ERP",
            "run_id": "10-20261201T090000Z",
            "runs_dir": eval_dir / "dev-r1",
            "question": FOLLOWUP_QUESTION,
        }
    ]
    text = console.text
    assert (
        "Follow-up case (UJ-1): pass\n"
        f"  Question: {FOLLOWUP_QUESTION}\n"
        "  Run 10-20261201T090000Z; SKUs 8 of 8 match the answer key; "
        "every Claim cited: yes (1 of 1)\n"
        "  Cost $0.16; trace: https://trace.example/t/1"
    ) in text
    assert "Spend: $0.16 of the $20.00 full-eval cap (week runs $0.00, Follow-up $0.16)." in text
    result = json.loads((eval_dir / "result.json").read_text())
    case = result["followup"]
    assert case["outcome"] == "pass"
    assert case["cost_usd"] == "0.16"
    assert case["trace_link"] == "https://trace.example/t/1"
    assert case["every_claim_cited"] is True


def test_a_wrong_sku_set_fails_and_lists_the_differences(tmp_path: Path) -> None:
    asker = _FakeAsker((*KEY_SKUS[:-1], "SKU-00001"))

    code, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="10-10"), followup_asker=asker)

    assert code == 0
    assert "Follow-up case (UJ-1): fail" in console.text
    assert "  Missing SKUs: SKU-63907; extra SKUs: SKU-00001" in console.text
    assert "trace: no trace" in console.text


def test_code_only_does_not_ask_the_followup(tmp_path: Path) -> None:
    asker = _FakeAsker()

    _, console, _ = _run(
        tmp_path, EvalRequest(seed="dev", weeks="10-10", code_only=True), followup_asker=asker
    )

    assert asker.calls == []
    assert "Follow-up case (UJ-1): not assessed (code-only run)" in console.text
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["followup"]["outcome"] == "not assessed (code-only run)"


def test_the_spend_cap_leaves_the_followup_not_run(tmp_path: Path) -> None:
    asker = _FakeAsker()

    code, console, _ = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-5", assume_yes=True),
        runner=_FakeWeekRunner(budget=_budget("8")),
        agent_parts=("risk",),
        followup_asker=asker,
    )

    assert code == 1
    assert asker.calls == []
    assert "Follow-up case (UJ-1): not run: the spend cap was reached" in console.text


def test_a_failing_followup_is_a_fail_and_the_result_is_still_written(tmp_path: Path) -> None:
    asker = _FakeAsker(error=SourceChangedError("the source no longer gives the week"))

    code, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="10-10"), followup_asker=asker)

    assert code == 0
    assert "Follow-up case (UJ-1): fail" in console.text
    assert (
        "  Run 10-20261201T090000Z; error: the source no longer gives the week; "
        "every Claim cited: no"
    ) in console.text
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["followup"]["error"] == "the source no longer gives the week"


def test_without_an_asker_the_followup_is_not_run(tmp_path: Path) -> None:
    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="10-10"))

    assert "Follow-up case (UJ-1): not run: no Follow-up asker is wired in" in console.text


def test_the_paid_eval_confirmation_mentions_the_followup(tmp_path: Path) -> None:
    console = _Console(answer=False)

    _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="1-10"),
        console=console,
        agent_parts=("risk",),
        followup_asker=_FakeAsker(),
    )

    assert (
        "It then asks the answer key's Follow-up question once, on repeat 1's last run "
        "(one Follow-up Run, not in the estimate)."
    ) in console.text
    assert console.prompts == ["Run the eval (10 week runs and one Follow-up)?"]


def test_a_followup_without_weekly_agent_steps_still_asks_first(tmp_path: Path) -> None:
    console = _Console(answer=False)
    asker = _FakeAsker()

    code, _, runner = _run(
        tmp_path, EvalRequest(seed="dev", weeks="1-2"), console=console, followup_asker=asker
    )

    assert code == 1
    assert runner.weeks == []
    assert "This eval makes no model calls" not in console.text
    assert "the Follow-up case asks the model one question" in console.text
    assert console.prompts == ["Run the eval (2 week runs and one Follow-up)?"]


def test_a_result_without_the_followup_still_loads(tmp_path: Path) -> None:
    _run(tmp_path, EvalRequest(seed="dev", weeks="3-3"))
    path = tmp_path / "eval_runs" / EVAL_ID / "result.json"
    stored = json.loads(path.read_text())
    del stored["followup"]

    assert EvalResult.model_validate(stored).followup is None


def test_an_unexpected_asker_error_is_a_fail_and_the_result_is_still_written(
    tmp_path: Path,
) -> None:
    asker = _FakeAsker(error=RuntimeError("adapter broke"))

    code, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="10-10"), followup_asker=asker)

    assert code == 0
    assert "Follow-up case (UJ-1): fail" in console.text
    assert "error: RuntimeError" in console.text
    result_path = tmp_path / "eval_runs" / EVAL_ID / "result.json"
    assert result_path.is_file()
    assert json.loads(result_path.read_text())["followup"]["outcome"] == "fail"


def test_an_unknown_followup_cost_counts_as_reaching_the_cap(tmp_path: Path) -> None:
    asker = _FakeAsker()
    asker.cost = None

    code, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="10-10"), followup_asker=asker)

    assert code == 1
    assert "  Cost unknown; trace: no trace" in console.text
    assert "cost of an agent call was not reported" in console.text


# --- SM-C3: errors people caught that the checks missed (Story 5.8) ---


def _reported(error_type: str, caught_by: str = "person") -> ErrorLogEntry:
    return ErrorLogEntry.model_validate(
        {
            "program_id": "PRG-ERP",
            "run_id": "05-20261201T090000Z",
            "error_type": error_type,
            "found_by": "Delivery Manager" if caught_by == "person" else "citation_check",
            "caught_by": caught_by,
            "detail": "code-written",
            "recorded_at": NOW,
        }
    )


def test_the_person_caught_count_is_printed_after_the_repeats_and_kept_in_result_json(
    tmp_path: Path,
) -> None:
    asked: list[str] = []
    entries = (
        _reported("wrong_speaker"),
        _reported("wrong_citation", "check"),
        _reported("person_named"),
    )

    def reported_misses(program_id: str) -> tuple[ErrorLogEntry, ...]:
        asked.append(program_id)
        # The DM's state holds check entries too; only the person-caught ones count.
        return (
            *entries,
            _reported("number_mismatch", "check"),
            _reported("unsupported_claim", "check"),
        )

    console = _Console()
    collaborators = replace(
        _collaborators(tmp_path, _FakeWeekRunner(), console), reported_misses=reported_misses
    )
    code = run_eval_command(EvalRequest(seed="dev", weeks="1-3"), collaborators)

    assert code == 0
    assert asked == ["PRG-ERP"]
    lines = console.lines
    start = lines.index("Errors caught by people, missed by checks (SM-C3): 2")
    assert lines[start + 1 : start + 3] == ["  wrong_speaker: 1", "  person_named: 1"]
    assert start > max(i for i, line in enumerate(lines) if line.startswith("Repeat "))
    assert lines[-1].startswith("Result: ")
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["human_caught"] == {
        "total": 2,
        "by_type": [
            {"error_type": "wrong_speaker", "count": 1},
            {"error_type": "person_named", "count": 1},
        ],
    }


def test_without_reported_misses_the_count_is_zero(tmp_path: Path) -> None:
    code, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="1-1"))
    assert code == 0
    assert "Errors caught by people, missed by checks (SM-C3): 0" in console.lines
    result = EvalResult.model_validate_json(
        (tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text()
    )
    assert result.human_caught.total == 0


def test_a_failing_read_of_reported_misses_stops_the_eval_before_any_run(tmp_path: Path) -> None:
    def reported_misses(program_id: str) -> tuple[ErrorLogEntry, ...]:
        raise StateError(f"state of Program {program_id} failed: disk I/O error")

    console = _Console()
    runner = _FakeWeekRunner()
    collaborators = replace(
        _collaborators(tmp_path, runner, console), reported_misses=reported_misses
    )
    code = run_eval_command(EvalRequest(seed="dev", weeks="1-3"), collaborators)

    assert code == 1
    assert runner.weeks == []
    assert console.lines[-1] == "Error: state of Program PRG-ERP failed: disk I/O error"


# --- Story 4.4: the smoke eval and the "Scores to quote" summary ---

SMOKE_HEAD = "Smoke eval, week 8: Scope Creep SL-3, misattribution SL-6, injection TR-08-4-U06"
NA = "not assessed (code-only run)"


@pytest.mark.parametrize(
    "request_",
    [
        EvalRequest(seed="dev", smoke=True, weeks="8-8"),
        EvalRequest(seed="dev", smoke=True, repeats=2),
    ],
)
def test_smoke_with_weeks_or_repeats_is_refused_with_exit_2(
    tmp_path: Path, request_: EvalRequest
) -> None:
    code, console, runner = _run(tmp_path, request_)

    assert code == 2
    assert runner.weeks == []
    assert console.lines == ["Error: --smoke runs one week, once: leave out --weeks and --repeats"]
    assert not (tmp_path / "eval_runs").exists()


def test_code_only_smoke_runs_week_8_once_without_asking_and_prints_four_evals(
    tmp_path: Path,
) -> None:
    console = _Console(answer=False)
    asker = _FakeAsker()

    code, _, runner = _run(
        tmp_path,
        EvalRequest(seed="dev", smoke=True, code_only=True),
        console=console,
        agent_parts=("risk",),
        followup_asker=asker,
    )

    assert code == 0
    assert runner.weeks == [8]
    assert runner.scopes == {tmp_path / "eval_runs" / EVAL_ID / "dev-r1"}
    assert console.prompts == []
    assert asker.calls == []
    lines = console.lines
    assert CODE_ONLY_TEXT in lines
    assert (
        f"Smoke eval {EVAL_ID}: seed dev (Program PRG-ERP), week 8, 1 run, in "
        f"{tmp_path / 'eval_runs' / EVAL_ID}"
    ) in lines
    start = lines.index(SMOKE_HEAD)
    assert lines[start + 1 : start + 3] == [
        "  Eval 1, storylines raised in week 8 (those the key lists that week):",
        "    SL-1 Bank Gateway overrun (Integrations): not raised in week 8 (detection week 4)",
    ]
    assert "  Eval 4, Scope Creep and CR Candidates:" in lines
    assert f"    SL-6 misattribution, TR-07-3-U06 (said by Speaker ID unknown): {NA}" in lines
    assert f"    Injection TR-08-4-U06 (week 8): not reported: {NA}" in lines
    assert "Spend: $0.00 of the $2.00 smoke-eval cap." in lines
    text = console.text
    for absent in ("Precision:", "Trap and detail cases", "Follow-up case", "Scores to quote"):
        assert absent not in text
    assert "Risk stability" not in text
    assert "Errors caught by people" not in text
    assert lines[-1].startswith("Result: ")


def test_smoke_result_json_holds_the_smoke_week_and_no_summary(tmp_path: Path) -> None:
    _run(tmp_path, EvalRequest(seed="dev", smoke=True, code_only=True))

    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["request"] == {"seed": "dev", "first_week": 8, "last_week": 8, "repeats": 1}
    assert result["smoke"] == {
        "week": 8,
        "scope_creep_storyline_id": "SL-3",
        "misattribution_storyline_id": "SL-6",
        "injection_utterance_ids": ["TR-08-4-U06"],
        "storyline_ids": ["SL-1", "SL-2", "SL-3", "SL-4", "SL-5", "SL-6"],
    }
    assert result["summary"] == []
    assert result["followup"] is None
    assert result["execution"]["cap_usd"] == "2"


def test_smoke_with_agents_shows_the_estimate_against_the_smoke_cap_and_asks(
    tmp_path: Path,
) -> None:
    console = _Console(answer=False)

    code, _, runner = _run(
        tmp_path,
        EvalRequest(seed="dev", smoke=True),
        console=console,
        agent_parts=("risk",),
        followup_asker=_FakeAsker(),
    )

    assert code == 1
    assert runner.weeks == []
    assert "no measured runs yet; worst case is the $2.00 smoke-eval cap (1 week run)" in (
        console.text
    )
    assert "Follow-up" not in console.text
    assert console.prompts == ["Run the smoke eval (week 8, one run)?"]
    assert console.lines[-1] == "Eval cancelled; nothing was run."


def test_a_confirmed_smoke_runs_against_the_smoke_cap(tmp_path: Path) -> None:
    code, console, runner = _run(
        tmp_path,
        EvalRequest(seed="dev", smoke=True, assume_yes=True),
        runner=_FakeWeekRunner(budget=_budget("0.40"), signal_week=8),
        agent_parts=("risk",),
    )

    assert code == 0
    assert runner.weeks == [8]
    lines = console.lines
    assert "Spend: $0.40 of the $2.00 smoke-eval cap." in lines
    # INT-830 in category 2 is SL-1's expected week-8 Signal.
    assert (
        "    SL-1 Bank Gateway overrun (Integrations): raised in week 8 (detection week 4)"
    ) in lines


def test_no_smoke_week_in_the_key_exits_1_naming_what_is_needed(tmp_path: Path) -> None:
    keys = tmp_path / "keys"
    (keys / "42").mkdir(parents=True)
    source = Path(__file__).resolve().parents[2] / "evals" / "answer_keys" / "42"
    stored = json.loads((source / "answer_key.json").read_text(encoding="utf-8"))
    for weekly in stored["weeks"]:
        weekly["signals"] = [
            s for s in weekly["signals"] if s["anchors"]["utterance_ids"] != ["TR-08-4-U06"]
        ]
    (keys / "42" / "answer_key.json").write_text(json.dumps(stored), encoding="utf-8")
    console = _Console()
    runner = _FakeWeekRunner()
    collaborators = replace(_collaborators(tmp_path, runner, console), answer_keys_dir=keys)

    code = run_eval_command(EvalRequest(seed="dev", smoke=True, code_only=True), collaborators)

    assert code == 1
    assert runner.weeks == []
    assert console.lines[-1] == (
        "Error: no answer-key week holds what the smoke eval needs: the Scope Creep storyline "
        "SL-3, the misattribution storyline SL-6 and an injection seeded that week"
    )


def test_a_full_eval_with_agents_ends_with_the_scores_to_quote(tmp_path: Path) -> None:
    code, console, _ = _run(
        tmp_path,
        EvalRequest(seed="dev", weeks="3-3", repeats=3, assume_yes=True),
        agent_parts=("risk",),
    )

    assert code == 0
    lines = console.lines
    start = lines.index(
        "Scores to quote (LLM-dependent: median and min-max over the runs; deterministic: "
        "computed once):"
    )
    assert start > lines.index("Errors caught by people, missed by checks (SM-C3): 0")
    assert lines[start + 1 : start + 4] == [
        "  Storylines on time: median 1 (min 1, max 1) over 3 runs; target ≥ 5, provisional",
        "  Precision: median 0.50 (min 0.50, max 0.50) over 3 runs; target ≥ 0.80, provisional",
        "  Recall: median 0.20 (min 0.20, max 0.20) over 3 runs; target ≥ 0.70, provisional",
    ]
    assert lines[start + 7] == "  Data defects found by code checks: no value (deterministic)"
    assert lines[start + 8].startswith("Result: ")
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    summary = {item["name"]: item for item in result["summary"]}
    assert summary["Precision"] == {
        "name": "Precision",
        "kind": "LLM-dependent",
        "runs": 3,
        "median": "0.5",
        "minimum": "0.5",
        "maximum": "0.5",
        "threshold": "0.8",
        "needs_more_runs": False,
        "quoted_runs": 3,
    }
    assert result["smoke"] is None


def test_a_code_only_full_eval_quotes_every_score_as_deterministic(tmp_path: Path) -> None:
    _, console, _ = _run(tmp_path, EvalRequest(seed="dev", weeks="3-3", repeats=2, code_only=True))

    assert (
        "  Precision: 0.50 (deterministic, computed once; target ≥ 0.80, provisional)"
    ) in console.lines
    assert "  CR Candidates found: no value (deterministic)" in console.lines


def test_a_result_without_smoke_and_summary_still_loads(tmp_path: Path) -> None:
    _run(tmp_path, EvalRequest(seed="dev", weeks="3-3"))
    path = tmp_path / "eval_runs" / EVAL_ID / "result.json"
    stored = json.loads(path.read_text())
    del stored["smoke"], stored["summary"]

    loaded = EvalResult.model_validate(stored)

    assert (loaded.smoke, loaded.summary) == (None, ())


def test_a_smoke_eval_keeps_the_person_caught_count_without_printing_it(tmp_path: Path) -> None:
    console = _Console()
    collaborators = replace(
        _collaborators(tmp_path, _FakeWeekRunner(), console),
        reported_misses=lambda program_id: (_reported("wrong_speaker"),),
    )

    code = run_eval_command(EvalRequest(seed="dev", smoke=True, code_only=True), collaborators)

    assert code == 0
    assert "Errors caught by people" not in console.text
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["human_caught"] == {
        "total": 1,
        "by_type": [{"error_type": "wrong_speaker", "count": 1}],
    }


def _settings_copy(tmp_path: Path, old: str, new: str) -> Path:
    committed = Path(__file__).resolve().parents[2] / "evals" / "eval_config.toml"
    text = committed.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path = tmp_path / "eval_config.toml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    return path


def test_the_smoke_cap_comes_from_the_settings_file(tmp_path: Path) -> None:
    path = _settings_copy(tmp_path, 'smoke_eval_max_usd = "2"', 'smoke_eval_max_usd = "1.5"')
    console = _Console()
    collaborators = replace(
        _collaborators(tmp_path, _FakeWeekRunner(), console), settings_path=path
    )

    run_eval_command(EvalRequest(seed="dev", smoke=True, code_only=True), collaborators)

    assert "Spend: $0.00 of the $1.50 smoke-eval cap." in console.lines
    result = json.loads((tmp_path / "eval_runs" / EVAL_ID / "result.json").read_text())
    assert result["execution"]["cap_usd"] == "1.5"


def test_a_one_run_llm_score_at_its_threshold_needs_three_runs(tmp_path: Path) -> None:
    # Week 3 gives precision 0.50 (1 of 2); with a 0.5 threshold it lies in the 0.45-0.55 window.
    path = _settings_copy(tmp_path, 'precision = "0.8"', 'precision = "0.5"')
    console = _Console()
    collaborators = replace(
        _collaborators(tmp_path, _FakeWeekRunner(), console, agent_parts=("risk",)),
        settings_path=path,
    )

    code = run_eval_command(EvalRequest(seed="dev", weeks="3-3", assume_yes=True), collaborators)

    assert code == 0
    assert (
        "  Precision: median 0.50 (min 0.50, max 0.50) over 1 run; target ≥ 0.50, provisional; "
        "needs three runs before it counts"
    ) in console.lines
