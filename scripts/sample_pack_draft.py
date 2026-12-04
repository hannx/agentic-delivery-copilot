"""Owner demo: the Pack writer drafts a SteerCo Pack with a fake model; no model is called.

Run ``uv run python scripts/sample_pack_draft.py`` and open ``out/steerco-draft.pptx``. The
Pack writer (Story 5.3) runs for real on the synthetic inputs of the Story 5.2 sample (Fact
Registry, effective state after two Overrides), with the model replaced by canned core and
rest outputs as Opus would return them. Code then adds what the model never writes (the
previous actions from the last final pack and the Benefits and KPIs placeholder), lists the
open items and checks every fact token. It prints the open items and the presenting notes
per slide. A third call (Story 5.4), with canned bullets, drafts the cover message; code adds
the statuses, writes it as plain text and checks it against the Executive summary slide, and
the output ends with it. ``--core-only`` skips the second call, so Budget, Actions and
Appendix become placeholders; ``--out`` writes elsewhere.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Final

import anyio
from sample_steerco_pack import (
    CONTEXT,
    PROGRAM_ID,
    UTT_SPONSOR,
    WI_VENDOR,
    sample_claims,
    sample_pack,
    sample_registry,
    sample_state,
)

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_writer import CoreNotes, PackCoreOutput, PackRestOutput, RestNotes
from delivery_contracts.signals import Signal
from delivery_contracts.steerco_pack import BudgetSection, PackClaim, PreviousAction, RiskSection
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.steerco_pptx import PptxSteercoRenderer
from delivery_copilot.application.cover_message_writer import write_cover_message
from delivery_copilot.application.pack_writer import write_steerco_pack
from delivery_copilot.domain.cover_message import CoverMessage
from delivery_copilot.domain.pack_draft import PackDraft, SlideKey
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.pack_writer_inputs import PackWriterInputs
from delivery_copilot.domain.steerco_deck import build_deck

DEFAULT_OUT: Final = Path("out/steerco-draft.pptx")


def _note(sentence: str) -> tuple[str]:
    return (sentence,)


def sample_core_output() -> PackCoreOutput:
    """The core slides as the Pack writer's first call returns them."""
    pack = sample_pack()
    risks = RiskSection(
        title=pack.risks.title, rows=pack.risks.rows[:1], so_what=pack.risks.so_what
    )
    return PackCoreOutput(
        executive_summary=pack.executive_summary,
        decisions_title=pack.decisions_title,
        decisions=pack.decisions,
        milestones=pack.milestones,
        risks=risks,
        change_requests_title=pack.change_requests_title,
        change_requests=pack.change_requests,
        notes=CoreNotes(
            cover=_note("Welcome the committee and say there are two decisions today."),
            agenda=_note("Walk the agenda quickly and name the two decisions sought."),
            executive_summary=(
                "Lead with the slip and say that go-live still holds.",
                "Point to the vendor as the one thing to watch.",
            ),
            decisions=_note("Say both decisions protect the cutover and take them in turn."),
            decision_details=(
                _note("Recommend the third rehearsal and ask for approval in the meeting."),
                _note("Ask for a priced Change Request before any build starts."),
            ),
            milestones=_note("Explain that the MS-03 slip now reaches the cutover window."),
            risks=_note("Ask the sponsor to escalate with the vendor."),
            change_requests=_note("Flag the CR Candidate as the DM's call, not yet agreed."),
        ),
    )


def sample_rest_output() -> PackRestOutput:
    """Budget, Actions and Appendix as the Pack writer's second call returns them."""
    pack = sample_pack()
    budget = BudgetSection(
        title=pack.budget.title, rows=pack.budget.rows[:3], so_what=pack.budget.so_what
    )
    return PackRestOutput(
        budget=budget,
        actions_title=pack.actions_title,
        next_period=pack.next_period,
        appendix=pack.appendix,
        notes=RestNotes(
            budget=_note("Compare with the approved baseline and say no new spend is asked."),
            actions=_note("Name the overdue action and agree a new date in the room."),
            appendix=_note("Offer the method slide only if asked."),
        ),
    )


def sample_previous_actions() -> tuple[PreviousAction, ...]:
    """The action list of the last final pack, as state returns it."""
    return sample_pack().previous_actions


def sample_signals() -> tuple[Signal, ...]:
    """The run's gated Signals behind the sample's Review Items."""

    def signal(signal_id: str, description: str, *, utterance: bool = False) -> Signal:
        citation = UTT_SPONSOR if utterance else WI_VENDOR
        return Signal(
            signal_id=signal_id,
            category=SignalCategory.RISK_AND_STATUS,
            anchors=SignalAnchors(work_item_ids=("WI-207",)),
            citations=(citation,),
            week=CONTEXT.reporting_week,
            level=RiskLevel.HIGH,
            description=description,
        )

    return (
        signal("SIG-004-001", "Vendor API delivery late"),
        signal("SIG-005-002", "Extra export format asked for", utterance=True),
        signal("SIG-005-003", "Duplicate supplier records"),
    )


def sample_inputs(
    previous_actions: tuple[PreviousAction, ...] | None = None,
) -> PackWriterInputs:
    """The Pack writer's inputs on the Story 5.2 sample's registry and effective state."""
    return PackWriterInputs(
        program_id=PROGRAM_ID,
        program_name=CONTEXT.program_name,
        week=CONTEXT.reporting_week,
        as_of=CONTEXT.as_of,
        meeting_date=CONTEXT.meeting_date,
        registry=sample_registry(),
        state=sample_state(),
        signals=sample_signals(),
        previous_actions=(
            sample_previous_actions() if previous_actions is None else previous_actions
        ),
    )


def sample_draft(*, core_only: bool = False) -> PackDraft:
    """The draft the Pack writer makes from the canned outputs."""
    llm = FakeLLM({AgentRole.PACK_WRITER: [sample_core_output(), sample_rest_output()]})

    async def write() -> PackDraft:
        return await write_steerco_pack(llm, sample_inputs(), core_only=core_only)

    return anyio.run(write)


def sample_cover_message_output() -> CoverMessageOutput:
    """The cover message's three bullets as the Pack writer's third call returns them."""
    return CoverMessageOutput(
        on_plan=(
            "The second data migration rehearsal slipped by "
            "[[fact:schedule_variance_time.ms_03]], but go-live still holds."
        ),
        business_help="We ask the sponsor to escalate the late API delivery with the vendor.",
        approvals=(
            "A third data migration rehearsal before cutover, and a priced Change Request "
            "for the extra export format."
        ),
    )


def sample_cover_message(draft: PackDraft) -> CoverMessage:
    """The cover message the Pack writer drafts for ``draft`` from the canned bullets."""
    llm = FakeLLM({AgentRole.PACK_WRITER: [sample_cover_message_output()]})

    async def write() -> CoverMessage:
        return await write_cover_message(llm, sample_inputs(), draft)

    return anyio.run(write)


def ready_version() -> PackVersion:
    """The sample draft as a pack version with every placeholder filled in: ready to be final."""
    draft = sample_draft()
    pack = draft.pack
    options = (
        pack.decisions[1]
        .options[0]
        .model_copy(update={"cost": PackClaim(text="Priced as a CR after the meeting")}),
        *pack.decisions[1].options[1:],
    )
    second = pack.decisions[1].model_copy(update={"owner": "Sponsor", "options": options})
    done = pack.previous_actions[1].model_copy(update={"owner": "Data lead"})
    cited = pack.executive_summary.claims[0].citations
    changes = pack.change_requests
    filled = pack.model_copy(
        update={
            "decisions": (pack.decisions[0], second),
            "previous_actions": (pack.previous_actions[0], done),
            "benefits": pack.benefits.model_copy(
                update={"title": "Benefits tracking starts after go-live"}
            ),
            "change_requests": (
                changes[0],
                changes[1].model_copy(
                    update={"description": PackClaim(text="Additional warehouse", citations=cited)}
                ),
            ),
            "appendix": pack.appendix.model_copy(
                update={"claims": (PackClaim(text="The weekly data", citations=cited),)}
            ),
        }
    )
    notes = tuple(
        replace(slide, sentences=("Say that tracking starts after go-live.",))
        if slide.slide is SlideKey.BENEFITS
        else slide
        for slide in draft.notes
    )
    ready = replace(draft, pack=filled, notes=notes)
    return PackVersion.from_draft(ready, 1, sample_cover_message_output())


def _cover_report(message: CoverMessage) -> list[str]:
    lines = ["", "Cover message:"]
    if message.open_items:
        lines += ["", "Cover message open items:"]
        lines += [f"- {item.location}: {item.text}" for item in message.open_items]
    lines += ["", message.text.rstrip("\n"), ""]
    status = "passed" if message.check.passed else f"failed: {message.check.detail}"
    client = "passed" if not message.client_checks else f"failed {len(message.client_checks)}"
    return [
        *lines,
        f"Cover message check {status}",
        f"Cover message client-safe and number checks {client}",
    ]


def _report(draft: PackDraft, out: Path) -> str:
    lines = [f"SteerCo Pack draft written to {out}", "", "Open items for the DM:"]
    lines += [f"- {item.location}: {item.text}" for item in draft.open_items]
    status = "passed" if draft.fact_check.passed else f"failed: {draft.fact_check.detail}"
    lines += ["", f"Fact token check {status}", "", "Presenting notes:"]
    for notes in draft.notes:
        label = notes.slide.value if notes.decision is None else f"decision {notes.decision + 1}"
        lines.append(f"- {label}: {' '.join(notes.sentences)}")
    if draft.cut_slides:
        lines += ["", f"Cut (placeholders): {', '.join(s.value for s in draft.cut_slides)}"]
    lines += _cover_report(sample_cover_message(draft))
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    """Write the drafted deck and print its open items and notes."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="where to write the .pptx")
    parser.add_argument("--core-only", action="store_true", help="skip the second model call")
    args = parser.parse_args(argv)
    out: Path = args.out
    draft = sample_draft(core_only=args.core_only)
    deck = build_deck(draft.pack, sample_registry(), sample_state(), sample_claims(), CONTEXT)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(PptxSteercoRenderer().render_steerco_pack(deck))
    sys.stdout.write(_report(draft, out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
