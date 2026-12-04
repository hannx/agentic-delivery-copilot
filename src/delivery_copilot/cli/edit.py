"""The ``copilot edit`` command: the DM changes the SteerCo Pack in plain language (FR-23).

``copilot edit --run <run_id> "<request>"`` turns the arguments into one typed
:class:`PackEditCommand` (AD-13) and hands it to the composition root, which makes one
conversational-editor call and writes the next version of the run's pack. The command prints
each changed location with its old and new text, one warning per kind and location (the
version is still written), every version's file and the edit log's counts. A blank request
is refused and nothing is written. Known failures end with one ``Error:`` line on stderr and
exit code 1.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_copilot.application.pack_edits import AppliedEdit
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.pack_edits import ChangedText, parse_pack_edit_command

EXIT_FAILED: Final = 1

Editor = Callable[..., AppliedEdit]
LoggingSetup = Callable[[Mapping[str, str] | None], None]


def _plural(count: int, word: str) -> str:
    return f"{count} {word}" if count == 1 else f"{count} {word}s"


def _changed(change: ChangedText) -> str:
    line = f'- {change.location}: "{change.old}" → "{change.new}"'
    if change.citations is None:
        return line
    return f"{line}; cites {change.citations[0]} → {change.citations[1]}"


def edit_text(applied: AppliedEdit) -> str:
    """Return what ``copilot edit`` prints for ``applied``."""
    lines = [
        f"SteerCo Pack version {applied.version.version} of run {applied.record.run_id} written.",
        "Changed:",
        *(_changed(change) for change in applied.changes),
    ]
    if applied.warnings:
        lines.append("Warnings:")
        lines += [f"- warning {w.kind.value} at {w.location}: {w.detail}" for w in applied.warnings]
    else:
        lines.append("Warnings: none")
    lines.append("Versions:")
    lines += [f"- v{n}: {path}" for n, path in enumerate(applied.version_paths, start=1)]
    log = applied.log
    lines.append(
        f"Edit log: {_plural(log.version_count, 'version')}, {_plural(log.edit_count, 'edit')}."
    )
    return "\n".join(lines)


def add_edit(
    app: typer.Typer, editor: Editor, env: Mapping[str, str] | None, configure: LoggingSetup
) -> None:
    """Add ``copilot edit`` to ``app``.

    Args:
        app: The ``copilot`` app.
        editor: Applies a typed edit command; replaced by a fake in tests.
        env: Where secrets are read; ``os.environ`` if None.
        configure: Sets up redacted logging from ``env``.
    """

    @app.command("edit")
    def edit(
        request: Annotated[str, typer.Argument(help="What to change, in quotes.")],
        run: Annotated[str, typer.Option("--run", help="Run ID of a run in review.")],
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
        """Change the run's SteerCo Pack draft in plain language; a new version is written."""
        configure(env)
        options: dict[str, object] = {"env": env}
        if program is not None:
            options["program_id"] = program
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        if config_dir is not None:
            options["config_dir"] = config_dir
        try:
            command = parse_pack_edit_command({"run_id": run, "request": request})
            applied = editor(command=command, **options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        typer.echo(edit_text(applied))
