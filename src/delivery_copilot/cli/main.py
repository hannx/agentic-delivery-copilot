"""The ``copilot`` command line (AD-13): ``copilot run --program <id> --week <n>``.

The CLI parses arguments, configures logging and calls the composition root; it never
builds adapters itself. Known failures end with one message on stderr and exit code 1.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.weekly_run import configure_logging, run_weekly
from delivery_copilot.domain.errors import CopilotError

EXIT_FAILED: Final = 1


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
    def run(
        program: Annotated[str, typer.Option("--program", help="Program ID, e.g. PRG-ERP.")],
        week: Annotated[int, typer.Option("--week", help="Program week to run.")],
        request: Annotated[
            str | None, typer.Option("--request", help="The DM's request, stored verbatim.")
        ] = None,
        runs_dir: Annotated[
            Path | None, typer.Option("--runs-dir", help="Root of the run folders.")
        ] = None,
        config_dir: Annotated[
            Path | None, typer.Option("--config-dir", help="Folder of Program configs.")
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
        try:
            started = runner(**options)
        except (CopilotError, ValueError) as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        record = started.record
        typer.echo(
            f"Run {record.run_id} created in {started.run_folder} "
            f"({started.snapshot.quarantined_count} quarantined records, "
            f"{len(record.gaps)} data gaps)"
        )

    return app


app = create_app()
"""The installed ``copilot`` command."""
