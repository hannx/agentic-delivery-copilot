"""Run an eval: each repeat in a fresh state scope, each week run and finalised in order.

Each (seed, repeat) gets its own folder ``<eval_dir>/<seed>-r<n>/`` as its runs root, so its
SQLite state is fresh and the Program's own ``runs/`` is never touched (AD-4). Each week is
finalised as recorded (no Overrides, no pack checks) before the next, so every run after the
first has a previous final week. The spend of each run comes from its run record (traces,
FR-54); a run with calls but unknown cost counts as reaching the cap (fail closed). A run does
not start when the spend so far plus the costliest run so far would pass the cap; the runs not
made are the eval's shortfall.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final, Protocol

from delivery_contracts.base import ContractModel
from delivery_contracts.signals import Signal
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.runs import RunRecord
from evals.errors import EvalScopeExistsError, EvalUsageError, HeldoutRefusedError
from evals.outputs import RunOutputs

logger = logging.getLogger(__name__)

DEV_SEED: Final = "dev"
HELDOUT_SEED: Final = "heldout"
SEED_FOLDERS: Final = {DEV_SEED: "42"}
"""Answer-key folder of each runnable seed; the held-out one is created only at prompt freeze."""
HELDOUT_NOT_CREATED: Final = (
    "the held-out Program does not exist yet: it is created only at prompt freeze "
    "(D4, Story 7.2), so no held-out eval can run"
)
_WEEK_RANGE: Final = re.compile(r"^(\d+)-(\d+)$")


class WeekRunner(Protocol):
    """Runs and finalises one Program week inside a given runs root (a state scope)."""

    def run_week(self, *, program_id: str, week: int, runs_dir: Path) -> StartedRun:
        """Start the Weekly Run of ``week`` with ``runs_dir`` as its runs root."""
        ...

    def finalise(self, *, run_id: str, program_id: str, runs_dir: Path) -> FinalisedRun:
        """Finalise run ``run_id`` in ``runs_dir`` as recorded."""
        ...


class EvalRun(ContractModel):
    """One run the eval made: its week, ID, agent cost and produced Signals.

    The Signals are the run's merged ones (code and analysts) with their final IDs.
    """

    repeat: int
    week: int
    run_id: str
    cost_usd: Decimal | None
    """Agent cost from traces; 0 without agent calls; None when calls reported no cost."""
    agent_calls: int
    signals: tuple[Signal, ...]
    outputs: RunOutputs | None = None
    """What the run produced beyond its Signals, for the trap and detail cases; None in
    results written before Story 4.2."""


class PlannedRun(ContractModel):
    """A (repeat, week) run of the eval plan."""

    repeat: int
    week: int


class EvalExecution(ContractModel):
    """What the eval ran, what it spent and what it did not run."""

    runs: tuple[EvalRun, ...]
    scopes: tuple[str, ...]
    """Scope folder names, relative to the eval folder (``dev-r1``, ...)."""
    spent_usd: Decimal
    """Sum of the known costs."""
    spend_unknown: bool
    """A run made calls whose cost is unknown, so the true spend may be higher."""
    cap_usd: Decimal
    cap_reached: bool
    shortfall: tuple[PlannedRun, ...]


@dataclass(frozen=True)
class CostEstimate:
    """Estimated spend of a planned eval from measured runs of earlier evals."""

    planned_runs: int
    measured_runs: int
    mean_usd: Decimal | None
    estimate_usd: Decimal | None
    """Mean measured cost per week run times planned runs; None with no measured runs."""
    cap_usd: Decimal


def resolve_seed(seed: str, *, allow_heldout: bool, head_is_tagged: Callable[[], bool]) -> str:
    """Return the answer-key folder name of ``seed``.

    Raises:
        HeldoutRefusedError: For the held-out seed: without ``allow_heldout``, on an untagged
            commit, and, until Story 7.2, always (owner decision D4).
        EvalUsageError: If the seed is unknown.
    """
    if seed == HELDOUT_SEED:
        if not allow_heldout:
            msg = "--seed heldout needs --allow-heldout"
            raise HeldoutRefusedError(msg)
        if not head_is_tagged():
            msg = "the held-out seed runs only against a tagged commit; HEAD is not tagged"
            raise HeldoutRefusedError(msg)
        raise HeldoutRefusedError(HELDOUT_NOT_CREATED)
    if seed not in SEED_FOLDERS:
        msg = f"unknown seed {seed!r}; seeds: {DEV_SEED}, {HELDOUT_SEED}"
        raise EvalUsageError(msg)
    return SEED_FOLDERS[seed]


def parse_weeks(text: str | None, key_weeks: Sequence[int]) -> range:
    """Return the weeks of ``--weeks a-b``; all answer-key weeks if ``text`` is None.

    Raises:
        EvalUsageError: If the text is not ``a-b`` with ``1 <= a <= b``, or a week is not in
            the answer key.
    """
    if text is None:
        return range(min(key_weeks), max(key_weeks) + 1)
    found = _WEEK_RANGE.fullmatch(text)
    if found is None:
        msg = f"--weeks must look like 1-10, got {text!r}"
        raise EvalUsageError(msg)
    first, last = int(found.group(1)), int(found.group(2))
    if first < 1 or first > last:
        msg = f"--weeks {text}: the first week must be at least 1 and not after the last"
        raise EvalUsageError(msg)
    missing = [week for week in range(first, last + 1) if week not in key_weeks]
    if missing:
        msg = (
            f"--weeks {text}: week {missing[0]} is not in the answer key "
            f"(weeks {min(key_weeks)}-{max(key_weeks)})"
        )
        raise EvalUsageError(msg)
    return range(first, last + 1)


def scope_folder(eval_dir: Path, seed: str, repeat: int) -> Path:
    """Return the state scope folder of a repeat: ``<eval_dir>/<seed>-r<repeat>``."""
    return eval_dir / f"{seed}-r{repeat}"


def _cost(record: RunRecord) -> tuple[Decimal | None, int]:
    budget = record.agent_budget
    if budget is None or budget.calls == 0:
        return Decimal(0), 0 if budget is None else budget.calls
    return budget.cost_usd, budget.calls


@dataclass
class _Spend:
    cap_usd: Decimal
    spent_usd: Decimal = Decimal(0)
    largest_usd: Decimal = Decimal(0)
    """The largest single-run cost measured so far: what the next run may cost."""
    unknown: bool = False

    def add(self, cost: Decimal | None) -> None:
        if cost is None:
            self.unknown = True
        else:
            self.spent_usd += cost
            self.largest_usd = max(self.largest_usd, cost)

    @property
    def reached(self) -> bool:
        return self.unknown or self.spent_usd >= self.cap_usd

    @property
    def next_run_blocked(self) -> bool:
        """At the cap, or a run as costly as the costliest so far would go past it (FR-53)."""
        return self.reached or self.spent_usd + self.largest_usd > self.cap_usd


Capture = Callable[[StartedRun], RunOutputs]
"""Records what a started run produced, for the trap and detail cases (Story 4.2)."""


def _run_one(
    runner: WeekRunner,
    *,
    program_id: str,
    plan: PlannedRun,
    scope: Path,
    capture: Capture | None = None,
) -> EvalRun:
    started = runner.run_week(program_id=program_id, week=plan.week, runs_dir=scope)
    runner.finalise(run_id=started.record.run_id, program_id=program_id, runs_dir=scope)
    cost, calls = _cost(started.record)
    return EvalRun(
        repeat=plan.repeat,
        week=plan.week,
        run_id=started.record.run_id,
        cost_usd=cost,
        agent_calls=calls,
        signals=started.signals,
        outputs=None if capture is None else capture(started),
    )


def execute_eval(  # noqa: PLR0913  # every part of the eval plan is a keyword
    *,
    runner: WeekRunner,
    program_id: str,
    seed: str,
    weeks: range,
    repeats: int,
    eval_dir: Path,
    cap_usd: Decimal,
    capture: Capture | None = None,
) -> EvalExecution:
    """Run and finalise every week of every repeat, each repeat in its own fresh scope.

    ``capture``, when given, records each run's structured output right after it ran.

    Raises:
        EvalScopeExistsError: If a scope folder already exists; nothing is run.
        CopilotError: If a run or finalisation fails.
    """
    scopes = [scope_folder(eval_dir, seed, repeat) for repeat in range(1, repeats + 1)]
    existing = [scope for scope in scopes if scope.exists()]
    if existing:
        msg = f"eval scope {existing[0]} already exists; an eval needs fresh state"
        raise EvalScopeExistsError(msg)
    plan = [PlannedRun(repeat=r, week=w) for r in range(1, repeats + 1) for w in weeks]
    spend = _Spend(cap_usd=cap_usd)
    runs: list[EvalRun] = []
    for index, planned in enumerate(plan):
        if spend.next_run_blocked:
            shortfall = tuple(plan[index:])
            break
        scope = scopes[planned.repeat - 1]
        scope.mkdir(parents=True, exist_ok=True)
        run = _run_one(runner, program_id=program_id, plan=planned, scope=scope, capture=capture)
        runs.append(run)
        spend.add(run.cost_usd)
        logger.info("Eval run %s of repeat %d made", run.run_id, planned.repeat)
    else:
        shortfall = ()
    return EvalExecution(
        runs=tuple(runs),
        scopes=tuple(scope.name for scope in scopes if scope.exists()),
        spent_usd=spend.spent_usd,
        spend_unknown=spend.unknown,
        cap_usd=cap_usd,
        cap_reached=spend.reached or bool(shortfall),
        shortfall=shortfall,
    )


def estimate_cost(
    measured: Sequence[EvalRun], *, planned_runs: int, cap_usd: Decimal
) -> CostEstimate:
    """Estimate an eval's spend: mean measured cost per week run times ``planned_runs``.

    Only runs that made agent calls with a known cost are measured runs.
    """
    costs = [run.cost_usd for run in measured if run.agent_calls > 0 and run.cost_usd is not None]
    if not costs:
        return CostEstimate(
            planned_runs=planned_runs,
            measured_runs=0,
            mean_usd=None,
            estimate_usd=None,
            cap_usd=cap_usd,
        )
    mean = sum(costs, Decimal(0)) / len(costs)
    return CostEstimate(
        planned_runs=planned_runs,
        measured_runs=len(costs),
        mean_usd=mean,
        estimate_usd=mean * planned_runs,
        cap_usd=cap_usd,
    )
