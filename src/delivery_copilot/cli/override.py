"""The ``copilot override`` commands: the DM changes a proposal of a run in review (FR-25).

``copilot override rag-status|risk-score|false-positive|cr-candidate --run <run_id>
--target <ID> ...`` turns the arguments into one typed Override command (AD-13) and hands
it to the composition root. Without ``--reason`` the DM is asked for one; a blank reason is
refused and nothing is recorded. Known failures end with one message on stderr and exit
code 1.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Annotated, Final

import typer

from delivery_contracts.answer_key import RagStatus
from delivery_copilot.application.overrides import RecordedOverride
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.override_commands import CRDecision, parse_override_command
from delivery_copilot.domain.report_section_overrides import KIND_LABELS

EXIT_FAILED: Final = 1
REASON_PROMPT: Final = "Reason for the Override"

Overrider = Callable[..., RecordedOverride]
LoggingSetup = Callable[[Mapping[str, str] | None], None]

RunOption = Annotated[str, typer.Option("--run", help="Run ID of a run in review.")]
TargetOption = Annotated[
    str, typer.Option("--target", help="ID of what to override, as listed on the Run Report.")
]
ReasonOption = Annotated[
    str | None, typer.Option("--reason", help="Why; asked for when not given. Required.")
]
ProgramOption = Annotated[
    str | None, typer.Option("--program", help="Program ID; found from the state if not given.")
]
RunsDirOption = Annotated[Path | None, typer.Option("--runs-dir", help="Root of the run folders.")]


def _recorded_line(recorded: RecordedOverride) -> str:
    override = recorded.override
    direction = override.direction.value.replace("_", " ")
    return (
        f"Override recorded on run {override.run_id}: {KIND_LABELS[override.kind]} "
        f"{override.target_id}, {override.original} -> {override.value} ({direction})."
    )


def build_override_app(
    overrider: Overrider, env: Mapping[str, str] | None, configure: LoggingSetup
) -> typer.Typer:
    """Return the ``override`` sub-app.

    Args:
        overrider: Records a typed Override command; replaced by a fake in tests.
        env: Where secrets are read; ``os.environ`` if None.
        configure: Sets up redacted logging from ``env``.
    """
    app = typer.Typer(
        no_args_is_help=True,
        help="Override what the copilot proposed in a run in review, with a reason.",
    )

    def record(
        fields: Mapping[str, object],
        reason: str | None,
        program: str | None,
        runs_dir: Path | None,
    ) -> None:
        configure(env)
        options: dict[str, object] = {}
        if program is not None:
            options["program_id"] = program
        if runs_dir is not None:
            options["runs_dir"] = runs_dir
        try:
            if reason is None:
                reason = typer.prompt(REASON_PROMPT, default="", show_default=False)
            command = parse_override_command({**fields, "reason": reason})
            recorded = overrider(command=command, **options)
        except CopilotError as error:
            typer.echo(f"Error: {error}", err=True)
            raise typer.Exit(EXIT_FAILED) from error
        typer.echo(_recorded_line(recorded))
        typer.echo(f"Run Report: {recorded.report_path}")

    @app.command("rag-status")
    def rag_status(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        run: RunOption,
        target: TargetOption,
        status: Annotated[RagStatus, typer.Option("--status", help="The DM's RAG Status.")],
        reason: ReasonOption = None,
        program: ProgramOption = None,
        runs_dir: RunsDirOption = None,
    ) -> None:
        """Set a Workstream's or Milestone's RAG Status."""
        fields = {"kind": "rag_status", "run_id": run, "target_id": target, "status": status}
        record(fields, reason, program, runs_dir)

    @app.command("risk-score")
    def risk_score(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        run: RunOption,
        target: TargetOption,
        likelihood: Annotated[int, typer.Option("--likelihood", help="Likelihood, 1 to 5.")],
        impact: Annotated[int, typer.Option("--impact", help="Impact, 1 to 5.")],
        reason: ReasonOption = None,
        program: ProgramOption = None,
        runs_dir: RunsDirOption = None,
    ) -> None:
        """Set a Risk's likelihood and impact; the Risk Score is computed from them."""
        fields = {
            "kind": "risk_score",
            "run_id": run,
            "target_id": target,
            "likelihood": likelihood,
            "impact": impact,
        }
        record(fields, reason, program, runs_dir)

    @app.command("false-positive")
    def false_positive(
        run: RunOption,
        target: TargetOption,
        reason: ReasonOption = None,
        program: ProgramOption = None,
        runs_dir: RunsDirOption = None,
    ) -> None:
        """Dismiss a Signal as a false positive."""
        record({"kind": "signal", "run_id": run, "target_id": target}, reason, program, runs_dir)

    @app.command("cr-candidate")
    def cr_candidate(  # noqa: PLR0913, PLR0917  # one parameter per CLI option
        run: RunOption,
        target: TargetOption,
        decision: Annotated[CRDecision, typer.Option("--decision", help="Accept or reject.")],
        reason: ReasonOption = None,
        program: ProgramOption = None,
        runs_dir: RunsDirOption = None,
    ) -> None:
        """Accept or reject a CR Candidate."""
        fields = {"kind": "cr_candidate", "run_id": run, "target_id": target, "decision": decision}
        record(fields, reason, program, runs_dir)

    return app
