"""The ``copilot`` command line (AD-13): run, finalise, override, ask, edit, demo, eval, more.

``copilot run --program <id> --week <n>`` starts a Weekly Run and says which final week it was
compared with; ``copilot finalise --run <run_id>`` makes a run final once its SteerCo Pack is
ready; ``copilot override <kind>`` records the DM's Override on a run in review
(``cli/override.py``); ``copilot ask --run <run_id> "<question>"`` asks a Follow-up question on
a recorded run (Story 6.2), prints the answer with its values filled in by code and the
Follow-up Run Report page, and exits with 1 when the orchestrator gave no answer. The CLI parses
arguments, configures logging and calls the composition root; it never builds adapters itself.
Known failures end with one message on stderr and exit code 1. ``--disable-source <operation>``
(repeatable) turns a week operation off for this run, so its data becomes a data gap; any other
value is a usage error (exit code 2). ``copilot eval --seed <dev|heldout> --weeks <a-b>
--repeats <n>`` runs a seed's weeks in fresh state scopes and scores them against the answer
key, then asks the key's Follow-up question once (the Follow-up case), and ends with the scores
to quote (median and min-max over the repeats); ``--code-only`` leaves the agent steps and the
Follow-up out, so no model is called; ``--smoke`` runs once on the one answer-key week that
holds the Scope Creep storyline, the misattribution trap and a seeded injection, against its own
spend cap, and prints catalogue evals 1, 4, 5 and 7; ``--runs-dir`` names where the DM's state
is read (no entry written, no state created) to count the errors people caught that checks
missed (SM-C3). ``copilot report-miss`` logs such an error on a recorded run
(``cli/report_miss.py``, Story 5.8). ``copilot edit --run <run_id> "<request>"`` changes the
run's SteerCo Pack draft in plain language and writes its next version (``cli/edit.py``, Story
5.6); ``copilot justify-number`` keeps a pack number that differs from its source
(``cli/justify_number.py``, Story 5.7). ``copilot demo`` replays UJ-1 offline from its
recording, records it, or runs one week live (``cli/demo.py``, Story 7.1). ``copilot
eval-report`` writes ``evals/report.md`` from the stored eval results, with no model call
(Story 4.5). This module is the one declared place where product code imports ``evals``
(``evals.command`` and ``evals.report_command``): it wires the composition root's week runner
into the eval, so ``evals`` never imports adapters. ``copilot run --trace-export <dir>`` also
writes the run's redacted trace to ``<dir>/<run_id>.trace.json`` and names the file (Story 7.5).
"""

from __future__ import annotations

import functools
from collections.abc import Callable, Mapping
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_contracts.source import SourceOperation
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.followup import AnsweredFollowup
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.demo import run_demo
from delivery_copilot.bootstrap.eval_run import (
    DEFAULT_EVAL_ROOT,
    EvalFollowupAsker,
    EvalWeekRunner,
    head_is_tagged,
    system_clock,
    weekly_agent_parts,
)
from delivery_copilot.bootstrap.followup import ask_weekly
from delivery_copilot.bootstrap.justify_number import justify_number_weekly
from delivery_copilot.bootstrap.pack_edit import edit_pack_weekly
from delivery_copilot.bootstrap.report_miss import report_miss_weekly, reported_misses
from delivery_copilot.bootstrap.weekly_run import (
    DEFAULT_RUNS_DIR,
    configure_logging,
    finalise_weekly,
    override_weekly,
    run_weekly,
    trace_export_file,
)
from delivery_copilot.cli.demo import Demo, add_demo
from delivery_copilot.cli.edit import Editor, add_edit
from delivery_copilot.cli.justify_number import Justifier, add_justify_number
from delivery_copilot.cli.override import Overrider, build_override_app
from delivery_copilot.cli.report_miss import Reporter, add_report_miss
from delivery_copilot.domain.errors import CopilotError
from evals.command import EvalCollaborators, EvalRequest, run_eval_command
from evals.report_command import (
    DEFAULT_REPORT_PATH,
    ReportCollaborators,
    ReportRequest,
    run_report_command,
)

EXIT_FAILED: Final = 1
NO_PREVIOUS_TEXT: Final = "No previous final week: no trends yet."


class WeekOperation(StrEnum):
    """The week operations ``--disable-source`` accepts; a test keeps them equal to the source's."""

    GET_PROGRAM = SourceOperation.GET_PROGRAM.value
    GET_WORK_ITEMS = SourceOperation.GET_WORK_ITEMS.value
    GET_STAFFING = SourceOperation.GET_STAFFING.value
    GET_FINANCE = SourceOperation.GET_FINANCE.value
    GET_CONTEXT = SourceOperation.GET_CONTEXT.value
    GET_TRANSCRIPTS = SourceOperation.GET_TRANSCRIPTS.value


class EvalSeed(StrEnum):
    """The seeds ``copilot eval --seed`` accepts."""

    DEV = "dev"
    HELDOUT = "heldout"


LoggingSetup = Callable[[Mapping[str, str] | None], None]


def _echo_error(line: str) -> None:
    typer.echo(line, err=True)


def _confirm(prompt: str) -> bool:
    return typer.confirm(prompt, default=False)


def evaluate(
    *,
    request: EvalRequest,
    env: Mapping[str, str] | None,
    eval_root: Path | None,
    runs_dir: Path | None = None,
) -> int:
    """Run ``copilot eval`` with the composition root's week runner; return the exit code.

    ``runs_dir`` is where the DM's state is read for reported misses; ``runs/`` if None.
    """
    clock = system_clock()
    week_runner = EvalWeekRunner(env=env, clock=clock)
    if request.code_only:
        week_runner = week_runner.code_only()
    collaborators = EvalCollaborators(
        week_runner=week_runner,
        agent_parts=weekly_agent_parts,
        head_is_tagged=head_is_tagged,
        now=clock.now,
        eval_root=eval_root or DEFAULT_EVAL_ROOT,
        echo=typer.echo,
        confirm=_confirm,
        echo_error=_echo_error,
        followup_asker=EvalFollowupAsker(env=env, clock=clock),
        reported_misses=functools.partial(reported_misses, runs_dir=runs_dir or DEFAULT_RUNS_DIR),
    )
    return run_eval_command(request, collaborators)


def report_evals(*, eval_root: Path | None, output: Path | None) -> int:
    """Write the eval report from the stored eval results; return the exit code.

    ``eval_root`` is ``eval_runs/`` and ``output`` is ``evals/report.md`` if None.
    """
    request = ReportRequest(
        eval_root=eval_root or DEFAULT_EVAL_ROOT, output=output or DEFAULT_REPORT_PATH
    )
    collaborators = ReportCollaborators(echo=typer.echo, echo_error=_echo_error)
    return run_report_command(request, collaborators)


def _add_eval(
    app: typer.Typer,
    evaluator: Callable[..., int],
    env: Mapping[str, str] | None,
    configure: LoggingSetup,
) -> None:
    """Add ``copilot eval`` to ``app``."""

    @app.command("eval")
    def eval_(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        seed: Annotated[EvalSeed, typer.Option("--seed", help="Seed to evaluate.")],
        weeks: Annotated[
            str | None,
            typer.Option(
                "--weeks", help="Weeks a-b, e.g. 1-10; every answer-key week if not given."
            ),
        ] = None,
        repeats: Annotated[
            int, typer.Option("--repeats", min=1, help="Repeats, each in its own fresh state.")
        ] = 1,
        allow_heldout: Annotated[
            bool, typer.Option("--allow-heldout", help="Allow the held-out seed.")
        ] = False,
        yes: Annotated[
            bool, typer.Option("--yes", help="Do not ask before an eval that calls the model.")
        ] = False,
        eval_root: Annotated[
            Path | None, typer.Option("--eval-root", help="Root of the eval folders.")
        ] = None,
        code_only: Annotated[
            bool,
            typer.Option(
                "--code-only",
                help="Run without the agent steps: no model calls; analyst-only cases are "
                "not assessed.",
            ),
        ] = False,
        runs_dir: Annotated[
            Path | None,
            typer.Option(
                "--runs-dir", help="Root of the run folders whose reported misses are counted."
            ),
        ] = None,
        smoke: Annotated[
            bool,
            typer.Option(
                "--smoke",
                help="Run the smoke eval: one week, once, scored on catalogue evals 1, 4, 5 and 7.",
            ),
        ] = False,
    ) -> None:
        """Run a seed's weeks in fresh state and score the Signals against the answer key."""
        configure(env)
        request = EvalRequest(
            seed=seed.value,
            weeks=weeks,
            repeats=repeats,
            allow_heldout=allow_heldout,
            assume_yes=yes,
            code_only=code_only,
            smoke=smoke,
        )
        options: dict[str, object] = {}
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        code = evaluator(request=request, env=env, eval_root=eval_root, **options)
        if code:
            raise typer.Exit(code)


def _add_eval_report(
    app: typer.Typer,
    reporter: Callable[..., int],
    env: Mapping[str, str] | None,
    configure: LoggingSetup,
) -> None:
    """Add ``copilot eval-report`` to ``app``."""

    @app.command("eval-report")
    def eval_report(
        eval_root: Annotated[
            Path | None, typer.Option("--eval-root", help="Root of the eval folders.")
        ] = None,
        output: Annotated[
            Path | None,
            typer.Option(
                "--output", help="Where the report is written; evals/report.md if not given."
            ),
        ] = None,
    ) -> None:
        """Write the eval report (evals/report.md) from the stored eval results."""
        configure(env)
        code = reporter(eval_root=eval_root, output=output)
        if code:
            raise typer.Exit(code)


def _comparison(started: StartedRun) -> str:
    previous = started.history.previous
    if previous is None:
        return NO_PREVIOUS_TEXT
    return f"Compared with final week {previous.week} (run {previous.run_id})."


def _pack_lines(started: StartedRun) -> list[str]:
    """The run's SteerCo Pack and how to change it, and what is missing; none if not asked for."""
    pack = started.pack
    if pack is None:
        return []
    lines = [f"Notice: {notice.text}" for notice in pack.notices]
    if pack.version is not None:
        lines = [
            f"SteerCo Pack version {pack.version.version} ({len(pack.open_items)} open items):",
            *(f"- {path}" for path in started.pack_paths),
            f'Change it with: copilot edit --run {started.record.run_id} "<request>"',
            *lines,
        ]
    return lines


def _followup_text(answered: AnsweredFollowup) -> str:
    followup = answered.followup
    return "\n".join(
        (
            f"Follow-up {followup.followup_id} on run {followup.run_id} "
            f"(week {followup.week}, {followup.run_status})",
            f"Question: {followup.question}",
            answered.answer_text,
            f"Follow-up Run Report: {answered.report_path}",
        )
    )


def _add_ask(
    app: typer.Typer,
    asker: Callable[..., AnsweredFollowup],
    env: Mapping[str, str] | None,
    configure: LoggingSetup,
) -> None:
    """Add ``copilot ask`` to ``app``."""

    @app.command()
    def ask(  # one parameter per CLI option
        question: Annotated[str, typer.Argument(help="The DM's question, in quotes.")],
        run: Annotated[str, typer.Option("--run", help="Run ID, e.g. 05-20261127T090507Z.")],
        program: Annotated[
            str | None,
            typer.Option("--program", help="Program ID; found from the state if not given."),
        ] = None,
        runs_dir: Annotated[
            Path | None, typer.Option("--runs-dir", help="Root of the run folders.")
        ] = None,
        config_dir: Annotated[
            Path | None, typer.Option("--config-dir", help="Folder of Program configs.")
        ] = None,
    ) -> None:
        """Ask a Follow-up question on a recorded run, without re-running its Weekly Run."""
        configure(env)
        options: dict[str, object] = {"run_id": run, "question": question, "env": env}
        if program is not None:
            options["program_id"] = program
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        if config_dir is not None:
            options["config_dir"] = config_dir
        try:
            answered = asker(**options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        typer.echo(_followup_text(answered))
        if not answered.answered:
            raise typer.Exit(EXIT_FAILED)


def _trace_export_line(export_dir: Path, run_id: str) -> str:
    """Name the run's trace export, or say it was not written (the tracer logged why)."""
    exported = trace_export_file(export_dir, run_id)
    if exported.is_file():
        return f"Trace export: {exported}"
    return "Trace export not written: see the warning above"


def create_app(  # noqa: PLR0913, PLR0917  # every collaborator is injectable for tests
    runner: Callable[..., StartedRun] = run_weekly,
    env: Mapping[str, str] | None = None,
    configure: LoggingSetup = configure_logging,
    finaliser: Callable[..., FinalisedRun] = finalise_weekly,
    evaluator: Callable[..., int] = evaluate,
    overrider: Overrider = override_weekly,
    asker: Callable[..., AnsweredFollowup] = ask_weekly,
    reporter: Reporter = report_miss_weekly,
    eval_reporter: Callable[..., int] = report_evals,
    editor: Editor = edit_pack_weekly,
    justifier: Justifier = justify_number_weekly,
    demo: Demo = run_demo,
) -> typer.Typer:
    """Return the ``copilot`` app.

    Args:
        runner: Starts the Weekly Run; replaced by a fake in tests.
        finaliser: Finalises a run; replaced by a fake in tests.
        evaluator: Runs an eval and returns its exit code; replaced by a fake in tests.
        overrider: Records an Override on a run in review; replaced by a fake in tests.
        asker: Asks a Follow-up question on a recorded run; replaced by a fake in tests.
        reporter: Records a miss the DM reports on a recorded run; replaced by a fake in tests.
        eval_reporter: Writes the eval report and returns its exit code; replaced by a fake in
            tests.
        editor: Applies the DM's edit to a run's SteerCo Pack; replaced by a fake in tests.
        justifier: Records a justified pack number; replaced by a fake in tests.
        demo: Replays, records or runs the UJ-1 demo; replaced by a fake in tests.
        env: Where secrets are read; ``os.environ`` if None.
        configure: Sets up redacted logging from ``env``.
    """
    app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)
    app.add_typer(build_override_app(overrider, env, configure), name="override")
    _add_ask(app, asker, env, configure)
    add_report_miss(app, reporter, env, configure)
    add_edit(app, editor, env, configure)
    add_justify_number(app, justifier, env, configure)
    add_demo(app, demo, env, configure)
    _add_eval(app, evaluator, env, configure)
    _add_eval_report(app, eval_reporter, env, configure)

    @app.callback()
    def main() -> None:
        """Agentic Delivery Copilot."""

    @app.command()
    def run(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        program: Annotated[str, typer.Option("--program", help="Program ID, e.g. PRG-ERP.")],
        week: Annotated[int, typer.Option("--week", min=1, help="Program week to run.")],
        request: Annotated[
            str | None, typer.Option("--request", help="The DM's request, stored verbatim.")
        ] = None,
        runs_dir: Annotated[
            Path | None, typer.Option("--runs-dir", help="Root of the run folders.")
        ] = None,
        config_dir: Annotated[
            Path | None, typer.Option("--config-dir", help="Folder of Program configs.")
        ] = None,
        disable_source: Annotated[
            list[WeekOperation] | None,
            typer.Option(
                "--disable-source",
                help="Turn a source operation off for this run (repeatable); it becomes a "
                "data gap.",
            ),
        ] = None,
        trace_export: Annotated[
            Path | None,
            typer.Option(
                "--trace-export",
                help="Also write the run's redacted trace to <DIR>/<run_id>.trace.json.",
            ),
        ] = None,
    ) -> None:
        """Start the Weekly Run of one Program week and create its run folder."""
        configure(env)
        options: dict[str, object] = {
            "program_id": program,
            "week": week,
            "request": request,
            "env": env,
        }
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        if config_dir is not None:
            options["config_dir"] = config_dir
        if disable_source:
            options["disabled_operations"] = tuple(
                SourceOperation(operation.value) for operation in disable_source
            )
        if trace_export is not None:
            options["trace_export"] = trace_export
        try:
            started = runner(**options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        record = started.record
        typer.echo(
            f"Run {record.run_id} created in {started.run_folder} "
            f"({started.snapshot.quarantined_count} quarantined records, "
            f"{len(record.gaps)} data gaps)"
        )
        typer.echo(f"Run Report: {started.report_path}")
        if trace_export is not None:
            typer.echo(_trace_export_line(trace_export, record.run_id))
        for line in (_comparison(started), *_pack_lines(started)):
            typer.echo(line)

    @app.command()
    def finalise(
        run: Annotated[str, typer.Option("--run", help="Run ID, e.g. 03-20261127T090507Z.")],
        program: Annotated[
            str | None,
            typer.Option("--program", help="Program ID; found from the state if not given."),
        ] = None,
        runs_dir: Annotated[
            Path | None, typer.Option("--runs-dir", help="Root of the run folders.")
        ] = None,
    ) -> None:
        """Finalise a run in review once its SteerCo Pack is ready; the copilot sends nothing."""
        configure(env)
        options: dict[str, object] = {"run_id": run}
        if program is not None:
            options["program_id"] = program
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        try:
            finalised = finaliser(**options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        typer.echo(f"Run {finalised.record.run_id} finalised: {finalised.final_folder}")
        for name in finalised.pack_files:
            typer.echo(f"- {finalised.final_folder / name}")

    return app


app = create_app()
"""The installed ``copilot`` command."""
