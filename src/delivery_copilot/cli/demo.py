"""The ``copilot demo`` command: UJ-1 replayed offline, recorded once, or one week live (FR-67).

``copilot demo`` replays the committed recording with no key, network or cost and labels every
output; ``--record`` (with ``--edit`` for extra pack edits) records it with the real model,
``--live --week <n>`` runs one week for real. Both ask before spending unless ``--yes``.
``--recording`` names another recording, ``--allow-fake-model`` lets a fake-model recording
replay, ``--out`` names the output folder. The command parses the options and calls the
composition root; known failures end with one ``Error:`` line on stderr and exit code 1.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_copilot.domain.errors import CopilotError

EXIT_FAILED: Final = 1

Demo = Callable[..., None]
LoggingSetup = Callable[[Mapping[str, str] | None], None]


def _confirm(prompt: str) -> bool:
    return typer.confirm(prompt, default=False)


def add_demo(
    app: typer.Typer, demo: Demo, env: Mapping[str, str] | None, configure: LoggingSetup
) -> None:
    """Add ``copilot demo`` to ``app``.

    Args:
        app: The ``copilot`` app.
        demo: Replays, records or runs live; replaced by a fake in tests.
        env: Where secrets are read; ``os.environ`` if None.
        configure: Sets up redacted logging from ``env``.
    """

    @app.command("demo")
    def demo_command(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        record: Annotated[
            bool,
            typer.Option("--record", help="Record the demo with the real model (asks first)."),
        ] = False,
        live: Annotated[
            bool, typer.Option("--live", help="Run one week for real (asks first).")
        ] = False,
        edit: Annotated[
            list[str] | None,
            typer.Option("--edit", help="One more pack edit to record (repeatable)."),
        ] = None,
        week: Annotated[
            int | None, typer.Option("--week", min=1, help="The week --live runs (default 5).")
        ] = None,
        yes: Annotated[
            bool, typer.Option("--yes", help="Do not ask before spending on model calls.")
        ] = False,
        out: Annotated[
            Path | None, typer.Option("--out", help="Output folder (default out/demo).")
        ] = None,
        recording: Annotated[
            Path | None,
            typer.Option("--recording", help="Recording folder (default runs/demo-recorded)."),
        ] = None,
        allow_fake_model: Annotated[
            bool,
            typer.Option(
                "--allow-fake-model", help="Replay a fake-model recording (tests and CI)."
            ),
        ] = False,
    ) -> None:
        """Replay the UJ-1 demo offline from its recording; or record it, or run a week live."""
        configure(env)
        options: dict[str, object] = {
            "record": record,
            "live": live,
            "edits": tuple(edit or ()),
            "week": week,
            "assume_yes": yes,
            "out": out,
            "recording": recording,
            "allow_fake_model": allow_fake_model,
            "env": env,
            "echo": typer.echo,
            "confirm": _confirm,
        }
        try:
            demo(**options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
