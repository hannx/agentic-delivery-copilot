"""Owner demo: finalise a SteerCo Pack: refused with every reason, fixed, then written.

Run ``uv run python scripts/sample_pack_finalise.py``. No model is called and no API key is
read: the real pipeline runs on the synthetic week 5 with a fake model, under
``out/pack-finalise/`` (``--out`` to change it). The fake Pack writer drafts a pack with one
mistake of each kind and never corrects it. Then, as the DM would with the CLI:

1. ``copilot finalise`` refuses and lists every failure with its fix; nothing is written;
2. ``copilot edit`` (a fake editor), ``copilot justify-number`` and ``copilot override`` fix
   them;
3. ``copilot finalise`` writes the final pack, the send copy, the cover message and the edit
   log into the run's ``final/`` folder. Nothing is sent.
"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from demo_fake_run import (
    CALL_COST,
    CALL_USAGE,
    PROGRAM_ID,
    FakeAnalysts,
    in_process_source,
    run_demo_week,
)
from pydantic import BaseModel
from sample_run_pack import (
    EXTRA_EXTRACT,
    EXTRACT_ITEM,
    run_core_output,
    run_cover_output,
    run_rest_output,
)

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_editor import PackEditOutput, TextChange
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput
from delivery_contracts.signals import Citation, UtteranceCitation, WorkItemCitation
from delivery_contracts.steerco_pack import PackClaim, RiskRow
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.finalise import FinalisedRun
from delivery_copilot.application.pack_edits import AppliedEdit
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.justify_number import justify_number_weekly
from delivery_copilot.bootstrap.pack_edit import edit_pack_weekly
from delivery_copilot.bootstrap.weekly_run import finalise_weekly, override_weekly
from delivery_copilot.cli.edit import edit_text
from delivery_copilot.domain.errors import PackNotReadyError
from delivery_copilot.domain.number_justifications import JustifyNumberCommand
from delivery_copilot.domain.override_commands import FalsePositiveOverride
from delivery_copilot.domain.pack_edits import PackEditCommand
from delivery_copilot.ports.llm import LLMPort

DEFAULT_OUT: Final = Path("out/pack-finalise")
RUNS_FOLDER: Final = "pack-finalise-runs"
"""The demo's own runs root under ``--out``; its Program folder is replaced on each run."""
START: Final = datetime(2026, 4, 7, 9, tzinfo=UTC)
WRONG_ITEM: Final = WorkItemCitation(work_item_id="INT-999")
WRONG_SPEAKER: Final = UtteranceCitation(
    utterance_id=EXTRA_EXTRACT.utterance_id, speaker_id="P-001"
)
SUPPORT: Final = "EUR 40,000 for extra support"
SUPPORT_LOCATION: Final = "decisions[0].options[0].cost.text"
SECOND_RISK: Final = "SIG-005-006"
LONG_TITLE: Final = (
    "One decision is needed now because the rehearsal date depends on the late data extract "
    "from the client"
)


class DemoClock:
    """Starts at the demo's fixed time and moves one second at each reading."""

    def __init__(self) -> None:
        """Start just before the first reading."""
        self.current = START

    def now(self) -> datetime:
        """Return the next second."""
        self.current += timedelta(seconds=1)
        return self.current


def careless_core() -> PackCoreOutput:
    """The core slides with wrong evidence, a long title, an unsourced number, no owners."""
    core = run_core_output()
    decision = core.decisions[0]
    accept = decision.options[0].model_copy(update={"cost": PackClaim(text=SUPPORT)})
    summary = core.executive_summary
    uncited = summary.claims[1].model_copy(update={"citations": ()})
    milestone = core.milestones.rows[0]
    late = milestone.variance.model_copy(update={"citations": (WRONG_ITEM,)})
    request = core.change_requests[0]
    asked = request.description.model_copy(update={"citations": (WRONG_SPEAKER,)})
    second = RiskRow(
        risk_id=SECOND_RISK,
        description=PackClaim(text="Finance setup may slip", citations=(EXTRACT_ITEM,)),
    )
    return core.model_copy(
        update={
            "executive_summary": summary.model_copy(
                update={"claims": (summary.claims[0], uncited)}
            ),
            "decisions_title": LONG_TITLE,
            "decisions": (
                decision.model_copy(update={"options": (accept, *decision.options[1:])}),
            ),
            "milestones": core.milestones.model_copy(
                update={"rows": (milestone.model_copy(update={"variance": late}),)}
            ),
            "risks": core.risks.model_copy(update={"rows": (*core.risks.rows, second)}),
            "change_requests": (request.model_copy(update={"description": asked}),),
        }
    )


def careless_rest() -> PackRestOutput:
    """The rest with an internal figure's name in the Budget slide's notes."""
    rest = run_rest_output()
    notes = rest.notes.model_copy(update={"budget": ("Say that the margin is safe.",)})
    return rest.model_copy(update={"notes": notes})


def careless_cover() -> CoverMessageOutput:
    """The cover message with a figure the Executive summary slide does not show."""
    return run_cover_output().model_copy(
        update={"approvals": "A partial extract, within [[fact:contract_value.program]]."}
    )


class CarelessModel(FakeAnalysts):
    """The demo's analysts and a Pack writer that repeats its mistakes when asked to revise."""

    def __call__(self, context: AgentRunContext) -> LLMPort:
        """Return the fake model of one run."""
        canned: dict[AgentRole, list[BaseModel]] = {r: [o] for r, o in self.outputs.items()}
        draft = [careless_core(), careless_rest()]
        canned[AgentRole.PACK_WRITER] = [*draft, *draft, *draft, careless_cover()]
        return FakeLLM(canned, tracer=context.tracer, usage=CALL_USAGE, cost_usd=CALL_COST)


def _change(
    location: str, new_text: str, citations: tuple[Citation, ...] | None = None
) -> TextChange:
    return TextChange(location=location, new_text=new_text, citations=citations)


def fixing_edits() -> tuple[tuple[str, PackEditOutput], ...]:
    """What the DM asks for, with the fake editor's answer to each."""
    core = run_core_output()
    evidence = (
        _change(
            "executive_summary.claims[1].text",
            core.executive_summary.claims[1].text,
            (EXTRACT_ITEM,),
        ),
        _change(
            "milestones.rows[0].variance.text",
            core.milestones.rows[0].variance.text,
            (EXTRACT_ITEM,),
        ),
        _change(
            "change_requests[0].description.text",
            core.change_requests[0].description.text,
            (EXTRA_EXTRACT,),
        ),
    )
    wording = (
        _change("decisions_title", core.decisions_title),
        _change("decisions[0].owner", "Client sponsor"),
        _change("benefits.title", "Benefits tracking starts after go-live"),
        _change("notes.benefits[0]", "Say that tracking starts after go-live."),
        _change("notes.budget[0]", "Say that nothing changed."),
        _change("cover_message.approvals", run_cover_output().approvals),
    )
    return (
        (
            "Cite the right Work Item and speaker on slides 3, 6 and 9",
            PackEditOutput(summary="Evidence corrected", changes=evidence),
        ),
        (
            "Shorten the decisions title, name the Client sponsor as owner, say benefits "
            "tracking starts after go-live, and take the money out of the budget note and "
            "the cover message",
            PackEditOutput(summary="Wording and owner fixed", changes=wording),
        ),
    )


@dataclass(frozen=True)
class FinaliseDemo:
    """One demo run, changed with the DM's commands."""

    runs_dir: Path
    started: StartedRun
    clock: DemoClock

    @property
    def run_id(self) -> str:
        """The demo run's ID."""
        return self.started.record.run_id

    def finalise(self) -> FinalisedRun:
        """``copilot finalise``."""
        return finalise_weekly(
            run_id=self.run_id,
            runs_dir=self.runs_dir,
            source_factory=in_process_source,
            clock=self.clock,
        )

    def edit(self, request: str, output: PackEditOutput) -> AppliedEdit:
        """``copilot edit``, answered by a fake editor."""
        llm = FakeLLM({AgentRole.CONVERSATIONAL_EDITOR: [output]})
        return edit_pack_weekly(
            command=PackEditCommand(run_id=self.run_id, request=request),
            runs_dir=self.runs_dir,
            env={},
            source_factory=in_process_source,
            clock=self.clock,
            llm_factory=lambda _context: llm,
        )

    def justify(self) -> str:
        """``copilot justify-number`` on the support cost; return the reason given."""
        reason = "Quoted by the client's supplier; not in the Program data"
        command = JustifyNumberCommand(
            run_id=self.run_id, location=SUPPORT_LOCATION, value="EUR 40,000", reason=reason
        )
        justify_number_weekly(command=command, runs_dir=self.runs_dir, clock=self.clock)
        return reason

    def dismiss(self) -> str:
        """``copilot override false-positive`` on the Risk without an owner; return the reason."""
        reason = "Finance setup is back on plan"
        command = FalsePositiveOverride(
            kind="signal", run_id=self.run_id, target_id=SECOND_RISK, reason=reason
        )
        override_weekly(command=command, runs_dir=self.runs_dir, clock=self.clock)
        return reason


def start_demo(out: Path) -> FinaliseDemo:
    """Run week 5 with the careless model in the demo's own, fresh runs root under ``out``."""
    runs_dir, clock = out / RUNS_FOLDER, DemoClock()
    shutil.rmtree(runs_dir / PROGRAM_ID, ignore_errors=True)
    started = run_demo_week(
        week=5, runs_dir=runs_dir, clock=clock, analysts=CarelessModel(), draft_pack=True
    )
    return FinaliseDemo(runs_dir, started, clock)


def run_demo(out: Path) -> str:
    """Run the demo under ``out`` and return what it prints."""
    demo = start_demo(out)
    command = f"$ copilot finalise --run {demo.run_id}"
    lines = [f"Run {demo.run_id} drafted a SteerCo Pack (fake model).", "", command]
    try:
        demo.finalise()
    except PackNotReadyError as refusal:
        lines += [f"Error: {refusal}", ""]
    for request, output in fixing_edits():
        applied = demo.edit(request, output)
        lines += [f'$ copilot edit --run {demo.run_id} "{request}"', edit_text(applied), ""]
    lines += [
        f"$ copilot justify-number --run {demo.run_id} --location '{SUPPORT_LOCATION}' "
        f"--value 'EUR 40,000' --reason \"{demo.justify()}\"",
        f"$ copilot override false-positive --run {demo.run_id} --target {SECOND_RISK} "
        f'--reason "{demo.dismiss()}"',
        "",
        command,
    ]
    final = demo.finalise()
    lines += [f"Run {demo.run_id} finalised. Nothing was sent. Its final folder holds:"]
    lines += [f"- {path}" for path in sorted(final.final_folder.iterdir())]
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Run the demo under ``--out`` and print each step."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where the run is written")
    out: Path = parser.parse_args(argv).out
    sys.stdout.write(run_demo(out).replace(f"{Path.cwd().resolve()}/", ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
