"""The ``copilot`` command line (AD-13): ``copilot run --program <id> --week <n>``.

The CLI parses arguments, configures logging and calls the composition root; it never
builds adapters itself. Known failures end with one message on stderr and exit code 1.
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
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.weekly_run import configure_logging, run_weekly
from delivery_copilot.domain.errors import CopilotError

EXIT_FAILED: Final = 1


class WeekOperation(StrEnum):
    """The week operations ``--disable-source`` accepts; a test keeps them equal to the source's."""

    GET_PROGRAM = SourceOperation.GET_PROGRAM.value
    GET_WORK_ITEMS = SourceOperation.GET_WORK_ITEMS.value
    GET_STAFFING = SourceOperation.GET_STAFFING.value
    GET_FINANCE = SourceOperation.GET_FINANCE.value
    GET_CONTEXT = SourceOperation.GET_CONTEXT.value
    GET_TRANSCRIPTS = SourceOperation.GET_TRANSCRIPTS.value


LoggingSetup = Callable[[Mapping[str, str] | None], None]


def create_app(
    runner: Callable[..., StartedRun] = run_weekly,
    env: Mapping[str, str] | None = None,
    configure: LoggingSetup = configure_logging,
) -> typer.Typer:
    """Return the ``copilot`` app.

    Args:
        runner: Starts the Weekly Run; replaced by a fake in tests.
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

    return app


app = create_app()
"""The installed ``copilot`` command."""
