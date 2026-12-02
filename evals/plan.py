"""What an eval runs: its weeks and repeats, its spend cap and layer, the smoke week if any.

A full eval runs the asked weeks (every answer-key week by default) against the full-eval
cap. ``--smoke`` runs once, on the week :func:`evals.smoke.pick_smoke_week` picks from the
answer key, against the smoke-eval cap (FR-53, Story 4.4).
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final

from delivery_contracts.answer_key import AnswerKey
from evals.errors import EvalUsageError
from evals.runner import parse_weeks
from evals.settings import EvalSettings
from evals.smoke import SmokeWeek, pick_smoke_week

FULL_LAYER: Final = "full-eval"
SMOKE_LAYER: Final = "smoke-eval"
SMOKE_USAGE_TEXT: Final = "--smoke runs one week, once: leave out --weeks and --repeats"


@dataclass(frozen=True)
class EvalPlan:
    """The weeks and repeats an eval runs, against which spend cap."""

    weeks: range
    repeats: int
    cap_usd: Decimal
    layer: str
    """The eval layer the cap belongs to, as the console names it."""
    smoke: SmokeWeek | None = None

    @property
    def planned_runs(self) -> int:
        """Week runs the plan makes."""
        return len(self.weeks) * self.repeats


def check_smoke_options(*, smoke: bool, weeks: str | None, repeats: int) -> None:
    """Refuse ``--smoke`` with a week range or more than one repeat.

    Raises:
        EvalUsageError: If the smoke eval is asked for with ``--weeks`` or ``--repeats`` > 1.
    """
    if smoke and (weeks is not None or repeats != 1):
        raise EvalUsageError(SMOKE_USAGE_TEXT)


def plan_eval(
    *, smoke: bool, weeks: str | None, repeats: int, key: AnswerKey, settings: EvalSettings
) -> EvalPlan:
    """The plan of a full eval, or of the smoke eval when ``smoke``.

    Raises:
        EvalUsageError: For a bad week range or bad smoke options.
        SmokeWeekNotFoundError: If no answer-key week qualifies as the smoke week.
    """
    check_smoke_options(smoke=smoke, weeks=weeks, repeats=repeats)
    if not smoke:
        return EvalPlan(
            weeks=parse_weeks(weeks, [weekly.week for weekly in key.weeks]),
            repeats=repeats,
            cap_usd=settings.spend.full_eval_max_usd,
            layer=FULL_LAYER,
        )
    week = pick_smoke_week(
        key, settings.smoke.scope_creep_storyline_id, settings.traps.misattribution_storyline_id
    )
    return EvalPlan(
        weeks=range(week.week, week.week + 1),
        repeats=1,
        cap_usd=settings.spend.smoke_eval_max_usd,
        layer=SMOKE_LAYER,
        smoke=week,
    )


def plan_header(plan: EvalPlan, *, eval_id: str, seed: str, program_id: str, eval_dir: Path) -> str:
    """The line that opens the eval's console output."""
    where = f"seed {seed} (Program {program_id})"
    if plan.smoke is not None:
        return f"Smoke eval {eval_id}: {where}, week {plan.smoke.week}, 1 run, in {eval_dir}"
    weeks = plan.weeks
    return (
        f"Eval {eval_id}: {where}, weeks {weeks.start}-{weeks[-1]}, "
        f"{plan.repeats} repeat(s), in {eval_dir}"
    )
