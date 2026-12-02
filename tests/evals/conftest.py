"""Hand-built eval results for the eval report tests (Story 4.5).

Each result is built the way ``copilot eval`` builds one: runs with known costs, scored by
the real scorers against the real dev answer key. The produced Signals are chosen by hand:
in week 3 one Signal on INT-830 in Signal Category 2 (the key expects it for SL-1, so SL-1 is
raised one week before its detection week 4) and one on WI-NONE, which the key does not
expect (a false positive).
"""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import pytest

from delivery_contracts.answer_key import AnswerKey, RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.signals import Signal, WorkItemCitation
from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR, load_answer_key
from evals.followup_scoring import FollowupCase
from evals.human_caught import HumanCaughtCount
from evals.repeats import summarise_scores
from evals.result import EvalRequestRecord, EvalResult, RepeatScore
from evals.runner import EvalExecution, EvalRun
from evals.scoring import score_eval
from evals.settings import RepeatSettings, Thresholds, TrapSettings
from evals.smoke import pick_smoke_week
from evals.trap_scoring import score_details

THRESHOLDS = Thresholds.model_validate(
    {"precision": "0.8", "recall": "0.7", "storylines_on_time": 5}
)
ResultFactory = Callable[..., EvalResult]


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


def _signals(week: int) -> tuple[Signal, ...]:
    if week != 3:
        return ()
    return (_signal(3, "INT-830", 1), _signal(3, "WI-NONE", 2))


@pytest.fixture(scope="session")
def dev_key() -> AnswerKey:
    return load_answer_key(DEFAULT_ANSWER_KEYS_DIR / "42").key


@pytest.fixture
def make_result(dev_key: AnswerKey) -> ResultFactory:
    """Return a builder of one stored eval result."""

    def build(
        eval_id: str,
        *,
        seed: str = "dev",
        code_only: bool = True,
        smoke: bool = False,
        repeats: int = 1,
        cost: str | None = "0",
        followup: FollowupCase | None = None,
        human_caught: HumanCaughtCount | None = None,
    ) -> EvalResult:
        smoke_week = pick_smoke_week(dev_key, "SL-3", "SL-6") if smoke else None
        weeks = range(1, 11) if smoke_week is None else range(smoke_week.week, smoke_week.week + 1)
        calls = 0 if code_only else 2
        runs = tuple(
            EvalRun(
                repeat=repeat,
                week=week,
                run_id=f"{week:02d}-r{repeat}-{eval_id}",
                cost_usd=None if cost is None else Decimal(cost),
                agent_calls=calls,
                signals=_signals(week),
            )
            for repeat in range(1, repeats + 1)
            for week in weeks
        )
        scores = tuple(
            RepeatScore(
                repeat=repeat,
                scope=f"{seed}-r{repeat}",
                scorecard=score_eval(
                    {run.week: run.signals for run in runs if run.repeat == repeat},
                    dev_key,
                    weeks,
                    THRESHOLDS,
                ),
                details=score_details(
                    [run for run in runs if run.repeat == repeat],
                    dev_key,
                    TrapSettings(),
                    code_only=code_only,
                ),
            )
            for repeat in range(1, repeats + 1)
        )
        known = [run.cost_usd for run in runs if run.cost_usd is not None]
        return EvalResult(
            eval_id=eval_id,
            program_id="PRG-ERP",
            request=EvalRequestRecord(
                seed=seed, first_week=weeks.start, last_week=weeks[-1], repeats=repeats
            ),
            additions=(),
            agent_parts=() if code_only else ("raid_analyst",),
            execution=EvalExecution(
                runs=runs,
                scopes=tuple(f"{seed}-r{repeat}" for repeat in range(1, repeats + 1)),
                spent_usd=sum(known, Decimal(0)),
                spend_unknown=cost is None,
                cap_usd=Decimal(2) if smoke else Decimal(20),
                cap_reached=cost is None,
                shortfall=(),
            ),
            scorecards=scores,
            code_only=code_only,
            followup=followup,
            human_caught=human_caught or HumanCaughtCount(),
            smoke=smoke_week,
            summary=()
            if smoke
            else summarise_scores(
                scores, code_only=code_only, thresholds=THRESHOLDS, rule=RepeatSettings()
            ),
        )

    return build
