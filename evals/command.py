"""``copilot eval``: run a seed's weeks in fresh scopes and score them (FR-49, FR-50, FR-53).

The single module the CLI imports from ``evals`` (``delivery_copilot.cli.main``). The CLI
wires in the week runner and the other collaborators from the composition root, so ``evals``
never imports adapters. Each repeat also prints its trap and detail cases (Story 4.2);
``--code-only`` runs without the agent steps. After the repeats it prints how many errors
people caught that the checks missed (SM-C3), read from the DM's state through a collaborator
(Story 5.8). Every count, rate and lead time printed here is
computed by code; rates and money are rounded once, here, for display.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Final

from delivery_contracts.answer_key import SignalAnchors
from delivery_contracts.error_log import ErrorLogEntry
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.domain.errors import CopilotError
from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR, LoadedAnswerKey, load_answer_key
from evals.errors import EvalError, EvalScopeExistsError
from evals.human_caught import count_human_caught, human_caught_lines
from evals.outputs import RunOutputs, capture_run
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
    parse_weeks,
    resolve_seed,
)
from evals.scoring import Scorecard, StorylineOutcome, StorylineStatus, score_eval
from evals.settings import DEFAULT_SETTINGS_PATH, EvalSettings, load_eval_settings
from evals.trap_report import stability_lines, trap_lines
from evals.trap_scoring import score_details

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


def _estimate_text(parts: Sequence[str], estimate: CostEstimate) -> str:
    head = f"The Weekly Run has agent steps ({', '.join(parts)}), so this eval calls the model."
    if estimate.estimate_usd is None or estimate.mean_usd is None:
        return (
            f"{head} Estimated cost: no measured runs yet; worst case is the "
            f"{_money(estimate.cap_usd)} full-eval cap ({estimate.planned_runs} week runs)."
        )
    return (
        f"{head} Estimated cost: {_money(estimate.estimate_usd)} for {estimate.planned_runs} "
        f"week runs ({_money(estimate.mean_usd)} per run, mean of {estimate.measured_runs} "
        f"measured runs); spend cap {_money(estimate.cap_usd)}."
    )


def _confirmed(
    request: EvalRequest,
    collaborators: EvalCollaborators,
    parts: Sequence[str],
    planned_runs: int,
    settings: EvalSettings,
) -> bool:
    echo = collaborators.echo
    if request.code_only:
        echo(CODE_ONLY_TEXT)
        return True
    if not parts:
        echo(NO_COST_TEXT)
        return True
    measured = earlier_runs(collaborators.eval_root, request.seed)
    cap = settings.spend.full_eval_max_usd
    echo(_estimate_text(parts, estimate_cost(measured, planned_runs=planned_runs, cap_usd=cap)))
    if request.assume_yes:
        return True
    return collaborators.confirm(f"Run the eval ({planned_runs} week runs)?")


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


def _spend_lines(execution: EvalExecution) -> list[str]:
    lines = [
        f"Spend: {_money(execution.spent_usd)} of the {_money(execution.cap_usd)} full-eval cap."
    ]
    if execution.spend_unknown:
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
        for line in _scorecard_lines(card):
            echo(line)
        if score.details is not None:
            for line in trap_lines(score.details):
                echo(line)
    if result.scorecards:
        for line in stability_lines(result.risk_stability, len(result.scorecards)):
            echo(line)
    for line in _spend_lines(result.execution):
        echo(line)


def _run(request: EvalRequest, collaborators: EvalCollaborators) -> int:
    echo = collaborators.echo
    seed_folder = resolve_seed(
        request.seed,
        allow_heldout=request.allow_heldout,
        head_is_tagged=collaborators.head_is_tagged,
    )
    settings = load_eval_settings(collaborators.settings_path)
    loaded = load_answer_key(collaborators.answer_keys_dir / seed_folder)
    weeks = parse_weeks(request.weeks, [weekly.week for weekly in loaded.key.weeks])
    eval_id = collaborators.now().astimezone(UTC).strftime(EVAL_ID_FORMAT)
    eval_dir = collaborators.eval_root / eval_id
    if eval_dir.exists():
        msg = f"eval folder {eval_dir} already exists; an eval needs fresh state"
        raise EvalScopeExistsError(msg)
    program_id = loaded.key.program_id
    parts = () if request.code_only else collaborators.agent_parts(program_id)
    if not _confirmed(request, collaborators, parts, len(weeks) * request.repeats, settings):
        echo(CANCELLED_TEXT)
        return EXIT_FAILED
    # Read before any run: a state failure must not throw away a finished (paid) eval.
    human_caught = count_human_caught(collaborators.reported_misses(program_id))
    echo(
        f"Eval {eval_id}: seed {request.seed} (Program {program_id}), weeks "
        f"{weeks.start}-{weeks[-1]}, {request.repeats} repeat(s), in {eval_dir}"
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
        cap_usd=settings.spend.full_eval_max_usd,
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
        human_caught=human_caught,
    )
    _report(result, eval_dir, echo)
    for line in human_caught_lines(result.human_caught):
        echo(line)
    echo(f"Result: {write_result(result, eval_dir)}")
    return EXIT_FAILED if execution.shortfall or execution.spend_unknown else EXIT_OK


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
