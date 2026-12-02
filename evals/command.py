"""``copilot eval``: run a seed's weeks in fresh scopes and score them (FR-49, FR-50, FR-53).

The single module the CLI imports from ``evals`` (``delivery_copilot.cli.main``). The CLI
wires in the week runner and the other collaborators from the composition root, so ``evals``
never imports adapters. Each repeat also prints its trap and detail cases (Story 4.2);
after the week runs, the answer key's Follow-up question is asked once, on repeat 1's last
run, and scored as the Follow-up case (Story 6.3). ``--code-only`` runs without the agent
steps and asks no Follow-up. After the repeats it prints how many errors people caught that
the checks missed (SM-C3), read from the DM's state through a collaborator (Story 5.8),
and ends with the "Scores to quote": median and min-max of each LLM-dependent score over the
repeats (Story 4.4). ``--smoke`` runs once, on the one week code picks from the answer key,
against its own spend cap, and prints only catalogue evals 1, 4, 5 and 7 (``evals/smoke.py``).
Every count, rate and lead time printed here is
computed by code; rates and money are rounded once, here, for display.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Final, Protocol

from delivery_contracts.answer_key import SignalAnchors
from delivery_contracts.error_log import ErrorLogEntry
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.followup import FollowupRecord
from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR, LoadedAnswerKey, load_answer_key
from evals.errors import EvalError, EvalScopeExistsError
from evals.followup_scoring import (
    FollowupCase,
    followup_cost,
    followup_cost_unknown,
    followup_failed,
    followup_lines,
    followup_not_assessed,
    followup_not_run,
    score_followup,
)
from evals.human_caught import count_human_caught, human_caught_lines
from evals.outputs import RunOutputs, capture_run
from evals.plan import (
    FULL_LAYER,
    SMOKE_LAYER,
    EvalPlan,
    check_smoke_options,
    plan_eval,
    plan_header,
)
from evals.repeats import summarise_scores, summary_lines
from evals.result import (
    EvalRequestRecord,
    EvalResult,
    RepeatScore,
    earlier_runs,
    write_result,
)
from evals.risk_scoring import risk_stability
from evals.runner import (
    CostEstimate,
    EvalExecution,
    WeekRunner,
    estimate_cost,
    execute_eval,
    resolve_seed,
    scope_folder,
)
from evals.scoring import Scorecard, StorylineOutcome, StorylineStatus, score_eval
from evals.settings import DEFAULT_SETTINGS_PATH, EvalSettings, load_eval_settings
from evals.smoke import smoke_lines
from evals.trap_report import stability_lines, trap_lines
from evals.trap_scoring import score_details

logger = logging.getLogger(__name__)

EXIT_OK: Final = 0
EXIT_FAILED: Final = 1
CENT: Final = Decimal("0.01")
EVAL_ID_FORMAT: Final = "eval-%Y%m%dT%H%M%SZ"
NO_COST_TEXT: Final = (
    "This eval makes no model calls and costs nothing: the Weekly Run has no agent steps "
    "yet, so only code raises Signals and the scores cover only what code catches."
)
CODE_ONLY_TEXT: Final = (
    "Code-only eval (--code-only): the Weekly Run's agent steps are left out, so no model is "
    'called and it costs nothing; cases that need analyst output read "not assessed '
    '(code-only run)".'
)
CANCELLED_TEXT: Final = "Eval cancelled; nothing was run."
FOLLOWUP_ESTIMATE_TEXT: Final = (
    "It then asks the answer key's Follow-up question once, on repeat 1's last run "
    "(one Follow-up Run, not in the estimate)."
)
FOLLOWUP_ONLY_TEXT: Final = (
    "The Weekly Run has no agent steps, so only code raises Signals; the Follow-up case asks "
    "the model one question (one Follow-up Run on repeat 1's last run), so this eval calls "
    "the model."
)
NO_ASKER_TEXT: Final = "no Follow-up asker is wired in"
CAP_REACHED_TEXT: Final = "the spend cap was reached"
FOLLOWUP_REPEAT: Final = 1
ANCHOR_FIELDS: Final = (
    "work_item_ids",
    "workstream_ids",
    "milestone_ids",
    "assumption_ids",
    "dependency_ids",
    "utterance_ids",
    "drawdown_ids",
)


@dataclass(frozen=True)
class EvalRequest:
    """The options of ``copilot eval``."""

    seed: str
    weeks: str | None = None
    """``a-b``; every answer-key week if None."""
    repeats: int = 1
    allow_heldout: bool = False
    assume_yes: bool = False
    """``--yes``: run without asking, even when the Weekly Run makes model calls."""
    code_only: bool = False
    """``--code-only``: run without the agent steps, so no model is called."""
    smoke: bool = False
    """``--smoke``: run the smoke week once and print catalogue evals 1, 4, 5 and 7."""


class FollowupAsker(Protocol):
    """Asks a Follow-up question on a recorded run in a given runs root (a state scope)."""

    def ask(
        self, *, program_id: str, run_id: str, runs_dir: Path, question: str
    ) -> tuple[FollowupRecord, str | None]:
        """Ask ``question`` on run ``run_id``; return the Follow-up and its trace URL, if any."""
        ...


def _no_reported_misses(program_id: str) -> tuple[ErrorLogEntry, ...]:
    """No DM state is wired in: no reported misses."""
    del program_id
    return ()


@dataclass(frozen=True)
class EvalCollaborators:
    """What the eval command needs from the outside, wired by the CLI."""

    week_runner: WeekRunner
    agent_parts: Callable[[str], tuple[str, ...]]
    """The agent parts of a Program's Weekly Run; empty when it makes no model calls."""
    head_is_tagged: Callable[[], bool]
    now: Callable[[], datetime]
    eval_root: Path
    """Folder of eval folders ``<eval_root>/<eval_id>/``."""
    echo: Callable[[str], None]
    confirm: Callable[[str], bool]
    answer_keys_dir: Path = DEFAULT_ANSWER_KEYS_DIR
    settings_path: Path = DEFAULT_SETTINGS_PATH
    echo_error: Callable[[str], None] | None = None
    """Where the one ``Error:`` line of a failure goes; ``echo`` if None."""
    followup_asker: FollowupAsker | None = None
    """Asks the Follow-up case's question; None leaves the case not run."""
    reported_misses: Callable[[str], Sequence[ErrorLogEntry]] = _no_reported_misses
    """The Program's person-caught Error Log entries from the DM's state.

    Read once, before any run; it never writes an entry and creates no state.
    """

    def error(self, line: str) -> None:
        """Write an error line."""
        (self.echo_error or self.echo)(line)


def _money(amount: Decimal) -> str:
    return f"${amount.quantize(CENT, rounding=ROUND_HALF_UP)}"


def _rate(rate: Decimal | None) -> str:
    return "n/a" if rate is None else str(rate.quantize(CENT, rounding=ROUND_HALF_UP))


def _weeks_word(count: int) -> str:
    return "week" if count == 1 else "weeks"


def _outcome_line(outcome: StorylineOutcome) -> str:
    head = f"{outcome.storyline_id} {outcome.name}: detection week {outcome.detection_week}, "
    raised = (
        "not raised"
        if outcome.first_raised_week is None
        else f"first raised week {outcome.first_raised_week}"
    )
    status = outcome.status.value
    if outcome.weeks_early:
        status += f", {outcome.weeks_early} {_weeks_word(outcome.weeks_early)} early"
    elif outcome.status is StorylineStatus.LATE and outcome.first_raised_week is not None:
        late = outcome.first_raised_week - outcome.detection_week
        status += f", {late} {_weeks_word(late)} late"
    return f"{head}{raised}: {status}"


def _anchor_text(anchors: SignalAnchors) -> str:
    return ", ".join(anchor for field in ANCHOR_FIELDS for anchor in getattr(anchors, field))


def _precision_line(card: Scorecard) -> str:
    if card.produced_count == 0:
        detail = "no produced Signals"
    elif card.precision is None:
        detail = f"no Signals left to score: {card.defect_matched_count} matched a data defect"
    else:
        scored = card.produced_count - card.defect_matched_count
        detail = f"{card.matched_produced_count} of {scored} produced Signals matched"
        if card.defect_matched_count:
            detail += f"; {card.defect_matched_count} more matched a data defect"
    return (
        f"  Precision: {_rate(card.precision)} ({detail}; "
        f"target ≥ {_rate(card.thresholds.precision)}, provisional)"
    )


def _scorecard_lines(card: Scorecard) -> list[str]:
    thresholds = card.thresholds
    lines = ["  Detection lead time:"]
    lines += [f"    {_outcome_line(outcome)}" for outcome in card.storylines]
    lines.append(
        f"  {card.on_time_count} of {card.counted_storylines} on time "
        f"(target ≥ {thresholds.storylines_on_time}, provisional)"
    )
    lines.append(_precision_line(card))
    recall = (
        "no expected Signals"
        if card.recall is None
        else f"{card.matched_expected_count} of {card.expected_count} expected Signals found"
    )
    lines.append(
        f"  Recall: {_rate(card.recall)} ({recall}; "
        f"target ≥ {_rate(thresholds.recall)}, provisional)"
    )
    lines.append(
        f"  Data defects: {card.found_defect_count} of {card.expected_defect_count} found "
        "(each counted in every week it is listed; scored apart from Signal precision and recall)"
    )
    if card.defect_misses:
        lines.append(f"  Data defects not found: {len(card.defect_misses)} (listed in result.json)")
    lines.append(f"  False positives for manual review: {len(card.false_positives)}")
    lines += [
        f"    week {fp.week} {fp.signal.signal_id} (category {fp.signal.category.value}) "
        f"{_anchor_text(fp.signal.anchors)}: {fp.signal.description}"
        for fp in card.false_positives
    ]
    lines.append(f"  Expected Signals not found: {len(card.misses)} (listed in result.json)")
    return lines


def _week_runs(count: int) -> str:
    return "1 week run" if count == 1 else f"{count} week runs"


def _estimate_text(parts: Sequence[str], estimate: CostEstimate, layer: str) -> str:
    head = f"The Weekly Run has agent steps ({', '.join(parts)}), so this eval calls the model."
    if estimate.estimate_usd is None or estimate.mean_usd is None:
        return (
            f"{head} Estimated cost: no measured runs yet; worst case is the "
            f"{_money(estimate.cap_usd)} {layer} cap ({_week_runs(estimate.planned_runs)})."
        )
    return (
        f"{head} Estimated cost: {_money(estimate.estimate_usd)} for "
        f"{_week_runs(estimate.planned_runs)} ({_money(estimate.mean_usd)} per run, mean of "
        f"{estimate.measured_runs} measured runs); spend cap {_money(estimate.cap_usd)}."
    )


def _asks_followup(request: EvalRequest, collaborators: EvalCollaborators) -> bool:
    asks = not request.code_only and not request.smoke
    return asks and collaborators.followup_asker is not None


def _confirmed(
    request: EvalRequest,
    collaborators: EvalCollaborators,
    parts: Sequence[str],
    plan: EvalPlan,
) -> bool:
    echo = collaborators.echo
    planned_runs = plan.planned_runs
    followup = _asks_followup(request, collaborators)
    if request.code_only:
        echo(CODE_ONLY_TEXT)
        return True
    if not parts and not followup:
        echo(NO_COST_TEXT)
        return True
    if parts:
        measured = earlier_runs(collaborators.eval_root, request.seed)
        estimate = estimate_cost(measured, planned_runs=planned_runs, cap_usd=plan.cap_usd)
        text = _estimate_text(parts, estimate, plan.layer)
        echo(f"{text} {FOLLOWUP_ESTIMATE_TEXT}" if followup else text)
    else:
        echo(FOLLOWUP_ONLY_TEXT)
    if request.assume_yes:
        return True
    if plan.smoke is not None:
        return collaborators.confirm(f"Run the smoke eval (week {plan.smoke.week}, one run)?")
    what = f"{planned_runs} week runs" + (" and one Follow-up" if followup else "")
    return collaborators.confirm(f"Run the eval ({what})?")


def _scores(
    execution: EvalExecution, loaded: LoadedAnswerKey, settings: EvalSettings, *, code_only: bool
) -> tuple[RepeatScore, ...]:
    scores: list[RepeatScore] = []
    for repeat in sorted({run.repeat for run in execution.runs}):
        runs = [run for run in execution.runs if run.repeat == repeat]
        weeks = range(runs[0].week, runs[-1].week + 1)
        produced = {run.week: run.signals for run in runs}
        card = score_eval(produced, loaded.key, weeks, settings.thresholds)
        details = score_details(runs, loaded.key, settings.traps, code_only=code_only)
        scope = execution.scopes[repeat - 1]
        scores.append(RepeatScore(repeat=repeat, scope=scope, scorecard=card, details=details))
    return tuple(scores)


def _capture(loaded: LoadedAnswerKey) -> Callable[[StartedRun], RunOutputs]:
    keys = {weekly.week: weekly for weekly in loaded.key.weeks}

    def capture(started: StartedRun) -> RunOutputs:
        return capture_run(started, keys[started.snapshot.week])

    return capture


def _spend_lines(execution: EvalExecution, followup: FollowupCase | None, layer: str) -> list[str]:
    cap = f"the {_money(execution.cap_usd)} {layer} cap"
    followup_usd = None if followup is None or followup.followup_id is None else followup.cost_usd
    if followup_usd is None:
        lines = [f"Spend: {_money(execution.spent_usd)} of {cap}."]
    else:
        lines = [
            f"Spend: {_money(execution.spent_usd + followup_usd)} of {cap} (week runs "
            f"{_money(execution.spent_usd)}, Follow-up {_money(followup_usd)})."
        ]
    if execution.spend_unknown or followup_cost_unknown(followup):
        lines.append(
            "The cost of an agent call was not reported, so the spend is unknown and counts "
            "as reaching the cap."
        )
    if execution.shortfall:
        missing = ", ".join(f"repeat {run.repeat} week {run.week}" for run in execution.shortfall)
        lines.append(f"Spend cap reached: the eval stopped. Runs not made: {missing}.")
    return lines


def _report(result: EvalResult, eval_dir: Path, echo: Callable[[str], None]) -> None:
    repeats = result.request.repeats
    for score in result.scorecards:
        card = score.scorecard
        echo(
            f"Repeat {score.repeat} of {repeats} (weeks {card.first_week}-{card.last_week}, "
            f"scope {eval_dir / score.scope})"
        )
        if result.smoke is not None:
            for line in smoke_lines(score, result.smoke):
                echo(line)
            continue
        for line in _scorecard_lines(card):
            echo(line)
        if score.details is not None:
            for line in trap_lines(score.details):
                echo(line)
    if result.scorecards and result.smoke is None:
        for line in stability_lines(result.risk_stability, len(result.scorecards)):
            echo(line)
    if result.followup is not None:
        for line in followup_lines(result.followup):
            echo(line)
    layer = FULL_LAYER if result.smoke is None else SMOKE_LAYER
    for line in _spend_lines(result.execution, result.followup, layer):
        echo(line)


def _followup_case(
    request: EvalRequest,
    collaborators: EvalCollaborators,
    execution: EvalExecution,
    loaded: LoadedAnswerKey,
    eval_dir: Path,
) -> FollowupCase:
    """Ask the key's Follow-up question once, on repeat 1's last run, and score the answer."""
    expected = loaded.key.follow_up
    if request.code_only:
        return followup_not_assessed(expected)
    asker = collaborators.followup_asker
    if asker is None:
        return followup_not_run(expected, NO_ASKER_TEXT)
    runs = [run for run in execution.runs if run.repeat == FOLLOWUP_REPEAT]
    if execution.cap_reached or not runs:
        # A repeat 1 without runs means a shortfall, which always reaches the cap.
        return followup_not_run(expected, CAP_REACHED_TEXT)
    run_id = runs[-1].run_id
    try:
        record, trace_link = asker.ask(
            program_id=loaded.key.program_id,
            run_id=run_id,
            runs_dir=scope_folder(eval_dir, request.seed, FOLLOWUP_REPEAT),
            question=expected.question,
        )
    except Exception as error:  # a failed Follow-up must not lose the paid week runs
        logger.warning("The Follow-up case on run %s failed: %s", run_id, type(error).__name__)
        text = str(error) if isinstance(error, CopilotError) else type(error).__name__
        return followup_failed(expected, run_id, text)
    return score_followup(record, expected, trace_link, followup_cost(record))


def _run(request: EvalRequest, collaborators: EvalCollaborators) -> int:
    echo = collaborators.echo
    check_smoke_options(smoke=request.smoke, weeks=request.weeks, repeats=request.repeats)
    seed_folder = resolve_seed(
        request.seed,
        allow_heldout=request.allow_heldout,
        head_is_tagged=collaborators.head_is_tagged,
    )
    settings = load_eval_settings(collaborators.settings_path)
    loaded = load_answer_key(collaborators.answer_keys_dir / seed_folder)
    plan = plan_eval(
        smoke=request.smoke,
        weeks=request.weeks,
        repeats=request.repeats,
        key=loaded.key,
        settings=settings,
    )
    weeks = plan.weeks
    eval_id = collaborators.now().astimezone(UTC).strftime(EVAL_ID_FORMAT)
    eval_dir = collaborators.eval_root / eval_id
    if eval_dir.exists():
        msg = f"eval folder {eval_dir} already exists; an eval needs fresh state"
        raise EvalScopeExistsError(msg)
    program_id = loaded.key.program_id
    parts = () if request.code_only else collaborators.agent_parts(program_id)
    if not _confirmed(request, collaborators, parts, plan):
        echo(CANCELLED_TEXT)
        return EXIT_FAILED
    # Read before any run: a state failure must not throw away a finished (paid) eval.
    human_caught = count_human_caught(collaborators.reported_misses(program_id))
    echo(
        plan_header(
            plan, eval_id=eval_id, seed=request.seed, program_id=program_id, eval_dir=eval_dir
        )
    )
    for addition in loaded.additions:
        echo(
            f"Answer-key addition, weeks {addition.weeks.first}-{addition.weeks.last}: "
            f"{addition.signal.description}. Reason: {addition.reason}"
        )
    execution = execute_eval(
        runner=collaborators.week_runner,
        program_id=program_id,
        seed=request.seed,
        weeks=weeks,
        repeats=request.repeats,
        eval_dir=eval_dir,
        cap_usd=plan.cap_usd,
        capture=_capture(loaded),
    )
    scores = _scores(execution, loaded, settings, code_only=not parts)
    result = EvalResult(
        eval_id=eval_id,
        program_id=program_id,
        request=EvalRequestRecord(
            seed=request.seed,
            first_week=weeks.start,
            last_week=weeks[-1],
            repeats=request.repeats,
        ),
        additions=loaded.additions,
        agent_parts=tuple(parts),
        execution=execution,
        scorecards=scores,
        risk_stability=risk_stability(
            [score.details.risks for score in scores if score.details is not None]
        ),
        code_only=not parts,
        followup=None
        if request.smoke
        else _followup_case(request, collaborators, execution, loaded, eval_dir),
        human_caught=human_caught,
        smoke=plan.smoke,
        summary=()
        if request.smoke
        else summarise_scores(
            scores, code_only=not parts, thresholds=settings.thresholds, rule=settings.repeats
        ),
    )
    _report(result, eval_dir, echo)
    if not request.smoke:
        for line in [*human_caught_lines(result.human_caught), *summary_lines(result.summary)]:
            echo(line)
    echo(f"Result: {write_result(result, eval_dir)}")
    unknown = execution.spend_unknown or followup_cost_unknown(result.followup)
    return EXIT_FAILED if execution.shortfall or unknown else EXIT_OK


def run_eval_command(request: EvalRequest, collaborators: EvalCollaborators) -> int:
    """Run ``copilot eval`` and return its exit code.

    0 when every planned run was made and scored; 1 for a refused or failed eval, a declined
    confirmation or a shortfall at the spend cap; 2 for a bad week range. Every failure ends
    with one ``Error:`` line.
    """
    try:
        return _run(request, collaborators)
    except EvalError as error:
        collaborators.error(f"Error: {error}")
        return error.exit_code
    except CopilotError as error:
        collaborators.error(f"Error: {error}")
        return EXIT_FAILED
