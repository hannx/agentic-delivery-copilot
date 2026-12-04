"""``copilot-judge``: collect examples, label them, calibrate the judge, score an eval.

The eval-only composition root of the cross-family judge (Story 4.3). It is its own command
because ``copilot`` is product code and must never reach the judge. The steps and what each
costs are in ``docs/judge-calibration-guide.md``.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_CEILING, Decimal
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_copilot.application.agent_steps import CheckRecorder
from delivery_copilot.application.support_verifier import SupportSession
from delivery_copilot.bootstrap.judge import (
    DEFAULT_EVAL_ROOT,
    DEFAULT_RUNS_DIR,
    DEFAULT_SUPPORT_AGREEMENT,
    build_judge_tracer,
    configure_judge_logging,
    connect_support_verifier,
    judge_api_key,
    save_support_agreement,
    support_verifier_settings,
)
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.ports.llm import LLMConfigError
from evals.errors import EvalError, EvalUsageError
from evals.judge.calibration import Calibration, calibrate, threshold_block
from evals.judge.collecting import eval_candidates, pack_candidates, rejected_candidates
from evals.judge.eval_scores import (
    eval_rubric_score,
    eval_tasks,
    judge_file,
    score_text,
    verdict_text,
)
from evals.judge.examples import JudgeStore, RecordFile, ScoreRecord, choose_examples, item_id
from evals.judge.labelling import label_examples
from evals.judge.mistral import MistralJudge
from evals.judge.port import JudgeAccountError, JudgePort
from evals.judge.prompting import judge_version
from evals.judge.rubrics import DEFAULT_RUBRICS_DIR, Rubric, RubricId, load_rubrics
from evals.judge.scoring import (
    JudgeSession,
    ScoreTask,
    ScoringOutcome,
    StopReason,
    estimate_usd,
    score_tasks,
)
from evals.judge.verifier import EchoRecorder, check_enough, labelled_claims, measure
from evals.report_command import read_results
from evals.report_context import quoted_eval
from evals.result import EvalResult, earlier_runs
from evals.runner import DEV_SEED, estimate_cost
from evals.settings import DEFAULT_SETTINGS_PATH, EvalSettings, JudgeSettings, load_eval_settings

CENT: Final = Decimal("0.01")
EVAL_COMMAND: Final = "uv run copilot eval --seed dev --weeks 1-10"
EVAL_WEEKS: Final = 10
GUIDE: Final = "docs/judge-calibration-guide.md"
NO_KEY: Final = f"MISTRAL_API_KEY is not set in this terminal: see {GUIDE}"
NO_EXAMPLES: Final = "there are no examples yet: run `uv run copilot-judge collect` first"
NO_LABELS: Final = "no example is labelled yet: run `uv run copilot-judge label` first"
RUN_ID_FORMAT: Final = "%Y%m%dT%H%M%SZ"


@dataclass(frozen=True)
class JudgeCli:
    """What the commands work with; tests replace the folders, the key and the judge."""

    store: JudgeStore = field(default_factory=JudgeStore)
    rubrics_dir: Path = DEFAULT_RUBRICS_DIR
    settings_path: Path = DEFAULT_SETTINGS_PATH
    eval_root: Path = DEFAULT_EVAL_ROOT
    runs_dir: Path = DEFAULT_RUNS_DIR
    env: Mapping[str, str] | None = None
    make_judge: Callable[[str, JudgeSettings], JudgePort] = MistralJudge
    configure_logging: Callable[[Mapping[str, str] | None], None] = configure_judge_logging
    connect_verifier: Callable[
        [str, CheckRecorder, Decimal, Mapping[str, str] | None], SupportSession
    ] = connect_support_verifier
    agreement_path: Path = DEFAULT_SUPPORT_AGREEMENT

    def settings(self) -> EvalSettings:
        """The eval settings."""
        return load_eval_settings(self.settings_path)

    def rubrics(self) -> dict[RubricId, Rubric]:
        """The rubrics."""
        return load_rubrics(self.rubrics_dir)


def _usd(amount: Decimal) -> str:
    """Dollars, rounded up to the cent so a cost is never understated."""
    return f"${amount.quantize(CENT, rounding=ROUND_CEILING)}"


def _no_output_text(settings: EvalSettings, eval_root: Path) -> str:
    """What to run when no stored eval holds agent output, and what it costs."""
    cap = settings.spend.full_eval_max_usd
    measured = estimate_cost(
        earlier_runs(eval_root, DEV_SEED), planned_runs=EVAL_WEEKS, cap_usd=cap
    )
    per_run = measured.mean_usd or settings.judge.week_run_usd
    return (
        "no stored eval holds agent output for the judge. Make one (it calls Claude and asks "
        f"before it starts):\n\n  {EVAL_COMMAND}\n\n"
        f"Estimated cost: about {_usd(per_run * EVAL_WEEKS)} for {EVAL_WEEKS} Weekly Runs "
        f"(measured), plus one Follow-up; spend cap of the Weekly Runs {_usd(cap)}."
    )


def collect_examples(deps: JudgeCli, eval_root: Path, runs_dir: Path) -> None:
    """Save examples of stored agent output, keeping those already there."""
    settings = deps.settings()
    existing = deps.store.examples.load()
    results, _ = read_results(eval_root)
    candidates = [*eval_candidates(results), *pack_candidates(runs_dir)]
    sizes = dict.fromkeys(RubricId, settings.judge.examples_per_rubric)
    sizes[RubricId.CLAIM_SUPPORT] = settings.judge.claim_support_examples
    if not candidates:
        raise EvalError(_no_output_text(settings, eval_root))
    chosen = choose_examples(
        candidates,
        existing,
        sizes,
        rejected_candidates(results),
        settings.judge.rejected_examples,
    )
    deps.store.examples.save(chosen)
    for rubric in deps.rubrics().values():
        count = sum(example.item.rubric is rubric.rubric_id for example in chosen)
        old = sum(example.item.rubric is rubric.rubric_id for example in existing)
        typer.echo(f"{rubric.title}: {count} examples ({count - old} new)")
    typer.echo("Next: uv run copilot-judge label")


def label(deps: JudgeCli) -> None:
    """Let the author label the examples that have no label yet."""
    rubrics = deps.rubrics()
    order = list(RubricId)
    # Within a rubric by ID, a hash of the text: the order says nothing about where a text is
    # from, so the author cannot tell which Claims the support verifier rejected.
    examples = sorted(
        deps.store.examples.load(), key=lambda e: (order.index(e.item.rubric), e.example_id)
    )
    labels = deps.store.labels.load()
    if not examples:
        raise EvalError(NO_EXAMPLES)
    outcome = label_examples(
        examples, labels, rubrics, save=deps.store.labels.save, read=input, echo=typer.echo
    )
    typer.echo(f"\nLabelled and saved: {outcome.labelled} of {outcome.total}.")
    if outcome.labelled < outcome.total:
        typer.echo("To continue: uv run copilot-judge label")
    else:
        typer.echo("Next: uv run copilot-judge verifier")


def _todo(
    tasks: Sequence[ScoreTask],
    records: Sequence[ScoreRecord],
    rubrics: Mapping[RubricId, Rubric],
    version: str,
    *,
    retry: bool,
) -> list[ScoreTask]:
    done = {
        (record.repeat, record.item_id)
        for record in records
        if record.is_current(rubrics[record.rubric].version, version)
        and (record.score is not None or not retry)
    }
    return [task for task in tasks if (task.repeat, item_id(task.item)) not in done]


def _outcome_lines(outcome: ScoringOutcome) -> list[str]:
    lines = [f"Scored {outcome.scored} texts; spent about {_usd(outcome.spent_usd)}."]
    left = f"{outcome.remaining} texts are left. Everything so far is saved"
    if outcome.stopped is StopReason.PAUSED:
        lines.append(f"Paused: {outcome.detail}. {left}: run the same command again later.")
    elif outcome.stopped is StopReason.INTERRUPTED:
        lines.append(f"Stopped. {left}: run the same command again to continue.")
    elif outcome.stopped is StopReason.SPEND_CAP:
        lines.append(f"The spend cap of one command is reached. {left}: run it again to continue.")
    return lines


def _score(
    deps: JudgeCli,
    tasks: Sequence[ScoreTask],
    file: RecordFile[ScoreRecord],
    *,
    yes: bool,
    retry: bool,
) -> StopReason | None:
    """Score what is left of ``tasks`` into ``file``; return why it stopped early, if it did.

    Raises:
        typer.Exit: If the cost was declined; nothing is sent.
    """
    settings, rubrics = deps.settings().judge, deps.rubrics()
    records = list(file.load())
    todo = _todo(tasks, records, rubrics, judge_version(settings.model), retry=retry)
    if not todo:
        return None
    key = judge_api_key(deps.env)
    if key is None:
        raise JudgeAccountError(NO_KEY)
    judge = deps.make_judge(key, settings)
    typer.echo(
        f"The judge ({settings.model}) will score {len(todo)} texts of synthetic data. Estimated "
        f"cost: about {_usd(estimate_usd(todo, rubrics, settings))}; spend cap "
        f"{_usd(settings.max_usd)}."
    )
    if not yes and not typer.confirm("Send them to the judge?"):
        typer.echo("Nothing was sent.")
        raise typer.Exit(1)
    run_id = f"judge-{datetime.now(UTC).strftime(RUN_ID_FORMAT)}"
    tracer, link = build_judge_tracer(run_id, deps.env)

    def save(record: ScoreRecord) -> None:
        key = (record.repeat, record.item_id)
        records[:] = [old for old in records if (old.repeat, old.item_id) != key]
        records.append(record)
        file.save(records)

    outcome = score_tasks(todo, JudgeSession(judge, tracer, settings, rubrics, link), save)
    for line in _outcome_lines(outcome):
        typer.echo(line)
    return outcome.stopped


def _exit_code(stopped: StopReason | None) -> int:
    return 1 if stopped is StopReason.SPEND_CAP else 0


def _calibration_line(
    rubric: Rubric, found: Calibration, settings: JudgeSettings, *, complete: bool
) -> str:
    block = threshold_block(found, settings) or (None if complete else "scoring is unfinished")
    text = (
        f"{rubric.title}: kappa {found.kappa_text(settings)}, {found.compared} labelled examples; "
        + ("a threshold may be used" if block is None else f"no threshold: {block}")
    )
    if found.not_scored:
        text += f"; {found.not_scored} got no valid score (--retry asks again)"
    if found.outdated:
        text += f"; {found.outdated} labels do not count: the rubric's text changed after them"
    return text


def calibrate_judge(deps: JudgeCli, *, yes: bool, retry: bool) -> int:
    """Score the labelled examples and print the agreement per rubric."""
    settings, rubrics = deps.settings().judge, deps.rubrics()
    data = deps.store.load()
    if not data.labels:
        raise EvalError(NO_LABELS)
    labelled = {(label.example_id, label.rubric_version) for label in data.labels}
    tasks = [
        ScoreTask(example.item)
        for example in data.examples
        if (example.example_id, rubrics[example.item.rubric].version) in labelled
    ]
    stopped = _score(deps, tasks, deps.store.scores, yes=yes, retry=retry)
    data = deps.store.load()
    for rubric in rubrics.values():
        found = calibrate(rubric, data, judge_version(settings.model))
        typer.echo(_calibration_line(rubric, found, settings, complete=stopped is None))
    return _exit_code(stopped)


def measure_verifier(deps: JudgeCli, *, yes: bool) -> int:
    """Compare the support verifier with the author's labels, print and save the agreement."""
    settings = deps.settings().judge
    claims = labelled_claims(deps.store.load(), deps.rubrics()[RubricId.CLAIM_SUPPORT])
    check_enough(claims, settings)
    role = support_verifier_settings()
    typer.echo(
        f"The support verifier ({role.model}) will judge your {len(claims)} labelled Claims of "
        f"synthetic data; spend cap {_usd(settings.verifier_max_usd)}."
    )
    if not yes and not typer.confirm("Send them to Claude?"):
        typer.echo("Nothing was sent.")
        raise typer.Exit(1)
    run_id = f"verifier-{datetime.now(UTC).strftime(RUN_ID_FORMAT)}"
    recorder = EchoRecorder(typer.echo)
    session = deps.connect_verifier(run_id, recorder, settings.verifier_max_usd, deps.env)
    agreement = measure(claims, session, role, settings, typer.echo)
    if agreement is None:
        return 1
    try:
        save_support_agreement(agreement, deps.agreement_path)
    except OSError as error:
        msg = f"{deps.agreement_path.name} cannot be written: {error.strerror}"
        raise EvalError(msg) from error
    typer.echo("Saved: the next Run Report shows it. Next: uv run copilot-judge calibrate")
    return 0


def _eval_to_score(deps: JudgeCli, eval_root: Path, eval_id: str | None) -> EvalResult:
    results, _ = read_results(eval_root)
    if eval_id is not None:
        found = next((result for result in results if result.eval_id == eval_id), None)
        if found is None:
            msg = f"no stored eval is called {eval_id!r}"
            raise EvalUsageError(msg)
        if not eval_tasks(found, deps.settings().judge):
            msg = f"{eval_id} holds nothing for the judge: choose an eval that called the model"
            raise EvalError(msg)
    else:
        quoted = quoted_eval(results, DEV_SEED)
        found = None if quoted is None else quoted.result
    if found is None or not eval_tasks(found, deps.settings().judge):
        raise EvalError(_no_output_text(deps.settings(), eval_root))
    return found


def score_eval(
    deps: JudgeCli, eval_root: Path, eval_id: str | None, *, yes: bool, retry: bool
) -> int:
    """Score a stored eval and print its scores per rubric."""
    settings = deps.settings()
    result = _eval_to_score(deps, eval_root, eval_id)
    file = judge_file(eval_root / result.eval_id)
    tasks = eval_tasks(result, settings.judge)
    stopped = _score(deps, tasks, file, yes=yes, retry=retry)
    data, records = deps.store.load(), file.load()
    typer.echo(f"Judge scores of {result.eval_id}:")
    for rubric in deps.rubrics().values():
        found = eval_rubric_score(result, records, rubric, settings.judge)
        calibration = calibrate(rubric, data, judge_version(settings.judge.model))
        verdict = verdict_text(found, calibration, settings.judge, settings.repeats)
        typer.echo(f"{rubric.title}: {score_text(found, settings.judge)}; {verdict}")
    if stopped is None:
        typer.echo("Next: uv run copilot eval-report")
    return _exit_code(stopped)


YesOption = Annotated[bool, typer.Option("--yes", help="Do not ask before calling the judge.")]
RetryOption = Annotated[
    bool, typer.Option("--retry", help="Ask again about texts that got no valid score.")
]
EvalRootOption = Annotated[
    Path | None, typer.Option("--eval-root", help="Root of the eval folders.")
]


def build_app(deps: JudgeCli | None = None) -> typer.Typer:
    """Return the ``copilot-judge`` command line."""
    cli = deps or JudgeCli()
    app = typer.Typer(
        no_args_is_help=True,
        add_completion=False,
        pretty_exceptions_enable=False,
        help="The eval judge: a model of another family, checked against the author's labels.",
    )

    def finish(command: Callable[[], int | None]) -> None:
        cli.configure_logging(cli.env)
        try:
            code = command()
        except (EvalError, CopilotError, LLMConfigError) as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(getattr(error, "exit_code", 1)) from error
        raise typer.Exit(code or 0)

    @app.command("collect")
    def collect(
        eval_root: EvalRootOption = None,
        runs_dir: Annotated[
            Path | None, typer.Option("--runs-dir", help="Runs folder read for SteerCo Packs.")
        ] = None,
    ) -> None:
        """Pick examples to label from stored agent output. Free: no model call."""
        finish(lambda: collect_examples(cli, eval_root or cli.eval_root, runs_dir or cli.runs_dir))

    @app.command("label")
    def label_() -> None:
        """Score the examples yourself, one by one. Stop and continue at any time."""
        finish(lambda: label(cli))

    @app.command("verifier")
    def verifier(yes: YesOption = False) -> None:
        """Measure how far the copilot's support verifier agrees with your labels."""
        finish(lambda: measure_verifier(cli, yes=yes))

    @app.command("calibrate")
    def calibrate_(yes: YesOption = False, retry: RetryOption = False) -> None:
        """Let the judge score your labelled examples and measure how far you agree."""
        finish(lambda: calibrate_judge(cli, yes=yes, retry=retry))

    @app.command("score")
    def score(
        eval_id: Annotated[
            str | None, typer.Option("--eval", help="Eval to score; the quoted dev eval if none.")
        ] = None,
        eval_root: EvalRootOption = None,
        yes: YesOption = False,
        retry: RetryOption = False,
    ) -> None:
        """Let the judge score a stored eval."""
        finish(lambda: score_eval(cli, eval_root or cli.eval_root, eval_id, yes=yes, retry=retry))

    return app


app = build_app()
