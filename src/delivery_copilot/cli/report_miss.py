"""The ``copilot report-miss`` command: the DM logs an error the checks missed (FR-45, SM-C3).

``copilot report-miss --run <run_id> --type <error type> --item <ID> [--note <text>]`` turns
the arguments into one typed :class:`ReportMissCommand` (AD-13) and hands it to the
composition root. Without ``--note`` the DM is asked for one; a blank note is refused and
nothing is recorded. Known failures end with one ``Error:`` line on stderr and exit code 1.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_contracts.error_log import ErrorLogEntry
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.miss_reports import REPORTABLE_TEXT, parse_report_miss_command

EXIT_FAILED: Final = 1
NOTE_PROMPT: Final = "Note on the miss"

Reporter = Callable[..., ErrorLogEntry]
LoggingSetup = Callable[[Mapping[str, str] | None], None]


def _recorded_line(entry: ErrorLogEntry) -> str:
    items = ", ".join(entry.source_refs)
    return (
        f"Miss recorded on run {entry.run_id}: {entry.error_type.value} on {items} "
        f"(caught by {entry.caught_by.value}, {entry.found_by})."
    )


def add_report_miss(
    app: typer.Typer, reporter: Reporter, env: Mapping[str, str] | None, configure: LoggingSetup
) -> None:
    """Add ``copilot report-miss`` to ``app``.

    Args:
        app: The ``copilot`` app.
        reporter: Records a typed miss report; replaced by a fake in tests.
        env: Where secrets are read; ``os.environ`` if None.
        configure: Sets up redacted logging from ``env``.
    """

    @app.command("report-miss")
    def report_miss(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        run: Annotated[str, typer.Option("--run", help="Run ID, in review or final.")],
        error_type: Annotated[
            str, typer.Option("--type", help=f"What went wrong: one of {REPORTABLE_TEXT}.")
        ],
        item: Annotated[
            str,
            typer.Option("--item", help="ID of the affected record, Signal, Review Item or fact."),
        ],
        note: Annotated[
            str | None, typer.Option("--note", help="What you found; asked for when not given.")
        ] = None,
        program: Annotated[
            str | None,
            typer.Option("--program", help="Program ID; found from the state if not given."),
        ] = None,
        runs_dir: Annotated[
            Path | None, typer.Option("--runs-dir", help="Root of the run folders.")
        ] = None,
    ) -> None:
        """Log an error you caught that the checks missed, on a recorded run."""
        configure(env)
        options: dict[str, object] = {}
        if program is not None:
            options["program_id"] = program
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        try:
            if note is None:
                note = typer.prompt(NOTE_PROMPT, default="", show_default=False)
            command = parse_report_miss_command(
                {"run_id": run, "error_type": error_type, "item_id": item, "note": note}
            )
            entry = reporter(command=command, **options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        typer.echo(_recorded_line(entry))
