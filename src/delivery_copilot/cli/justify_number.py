"""The ``copilot justify-number`` command: the DM keeps a number that has no source (FR-27).

``copilot justify-number --run <run_id> --location <where> --value "<pack value>" --reason
"<why>"`` turns the arguments into one typed :class:`JustifyNumberCommand` (AD-13). ``copilot
finalise`` prints the command for each number that differs from its source. Without a reason
it is refused and nothing is recorded. Known failures end with one ``Error:`` line on stderr
and exit code 1.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_copilot.application.number_justifications import RecordedJustification
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.number_justifications import parse_justify_number_command

EXIT_FAILED: Final = 1
NO_SOURCE: Final = "no source value"

Justifier = Callable[..., RecordedJustification]
LoggingSetup = Callable[[Mapping[str, str] | None], None]


def _recorded_text(recorded: RecordedJustification) -> str:
    entry = recorded.justification
    return (
        f"Number justified on run {entry.run_id} at {entry.location}: pack value "
        f"{entry.pack_value}, source value {entry.source_value or NO_SOURCE}.\n"
        f"Run Report: {recorded.report_path}"
    )


def add_justify_number(
    app: typer.Typer, justifier: Justifier, env: Mapping[str, str] | None, configure: LoggingSetup
) -> None:
    """Add ``copilot justify-number`` to ``app``.

    Args:
        app: The ``copilot`` app.
        justifier: Records a typed justification; replaced by a fake in tests.
        env: Where secrets are read; ``os.environ`` if None.
        configure: Sets up redacted logging from ``env``.
    """

    @app.command("justify-number")
    def justify_number(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        run: Annotated[str, typer.Option("--run", help="Run ID of a run in review.")],
        location: Annotated[
            str, typer.Option("--location", help="Where the number is, as finalise lists it.")
        ],
        value: Annotated[str, typer.Option("--value", help="The number as the pack writes it.")],
        reason: Annotated[
            str | None, typer.Option("--reason", help="Why it differs from its source.")
        ] = None,
        program: Annotated[
            str | None,
            typer.Option("--program", help="Program ID; found from the state if not given."),
        ] = None,
        runs_dir: Annotated[
            Path | None, typer.Option("--runs-dir", help="Root of the run folders.")
        ] = None,
    ) -> None:
        """Keep a SteerCo Pack number that differs from its source, with a reason."""
        configure(env)
        options: dict[str, object] = {}
        if program is not None:
            options["program_id"] = program
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        try:
            command = parse_justify_number_command(
                {"run_id": run, "location": location, "value": value, "reason": reason}
            )
            recorded = justifier(command=command, **options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        typer.echo(_recorded_text(recorded))
