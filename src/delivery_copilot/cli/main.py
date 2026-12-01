"""The ``copilot`` command line (AD-13): ``copilot run`` and ``copilot finalise``.

``copilot run --program <id> --week <n>`` starts a Weekly Run and says which final week it
was compared with; ``copilot finalise --run <run_id>`` makes a run final. The CLI parses
arguments, configures logging and calls the composition root; it never builds adapters
itself. Known failures end with one message on stderr and exit code 1.
``--disable-source <operation>`` (repeatable) turns a week operation off for this run, so
its data becomes a data gap; any other value is a usage error (exit code 2).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_contracts.source import SourceOperation
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.weekly_run import configure_logging, finalise_weekly, run_weekly
from delivery_copilot.domain.errors import CopilotError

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


LoggingSetup = Callable[[Mapping[str, str] | None], None]


def _comparison(started: StartedRun) -> str:
    previous = started.history.previous
    if previous is None:
        return NO_PREVIOUS_TEXT
    return f"Compared with final week {previous.week} (run {previous.run_id})."


def create_app(
    runner: Callable[..., StartedRun] = run_weekly,
    env: Mapping[str, str] | None = None,
    configure: LoggingSetup = configure_logging,
    finaliser: Callable[..., FinalisedRun] = finalise_weekly,
) -> typer.Typer:
    """Return the ``copilot`` app.

    Args:
        runner: Starts the Weekly Run; replaced by a fake in tests.
        finaliser: Finalises a run; replaced by a fake in tests.
        env: Where secrets are read; ``os.environ`` if None.
        configure: Sets up redacted logging from ``env``.
    """
    app = typer.Typer(no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False)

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
        typer.echo(_comparison(started))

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
        """Finalise a run in review: write its final/ folder and record it as final."""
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

    return app


app = create_app()
"""The installed ``copilot`` command."""
