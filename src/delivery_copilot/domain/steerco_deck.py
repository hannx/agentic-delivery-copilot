"""Building the SteerCo deck view from a pack, the Fact Registry and the effective state.

:func:`build_deck` decides everything the pptx adapter draws (FR-18 to FR-20, G-8):

- **Order** (:func:`slide_order`): the FR-18 order; the Change requests slide is dropped
  when no change request row shows (approved CR, or CR Candidate not dismissed as a false
  positive); the Previous actions slide moves right after the Agenda when a previous action
  is overdue (open and due before the meeting date, :func:`is_overdue`).
- **Values**: a fact token ``[[fact:<id>]]`` shows :func:`resolve_fact` text (an unknown
  one the ``[Missing figure]`` placeholder); RAG Status, Risk Score and CR Candidate status
  are the effective values looked up by stable ID (an unknown ID shows ``[Status]`` or
  ``[Score]``); an overridden value is followed by a review note with the copilot's
  original; a Risk dismissed as a false positive is left out.
- **Runs**: each Claim's Citations follow it as their own run (:func:`pack_citation_label`),
  then ``[Unverified]`` if the :class:`ClaimIndex` holds it.
- **Footers and section labels**: every content slide (Read-back included) gets the
  source, the as-of date (``DD Mon YYYY``), its page number and its section label; the
  Cover and the divider get none. The Cover is marked ``Confidential · Pre-read``.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from datetime import date
from typing import Final

from delivery_contracts.facts import FactRegistry
from delivery_contracts.steerco_pack import (
    ChangeRequestKind,
    ChangeRequestRow,
    PackClaim,
    PreviousAction,
    RiskRow,
    SteercoPack,
)
from delivery_copilot.domain.claims import ClaimIndex
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_draft import SlideNotes
from delivery_copilot.domain.steerco_deck_decisions import (
    NO_DECISIONS_TEXT,
    decision_detail_slide,
    decisions_slide,
)
from delivery_copilot.domain.steerco_deck_values import (
    MISSING_FIGURE,
    SCORE_PLACEHOLDER,
    SEPARATOR,
    STATUS_PLACEHOLDER,
    DeckValues,
    deck_date,
    pack_citation_label,
    text_paragraph,
)
from delivery_copilot.domain.steerco_deck_view import (
    SECTION_LABELS,
    Box,
    Cell,
    Footer,
    Layout,
    Paragraph,
    RunKind,
    SlideKind,
    SlideView,
    SteercoDeck,
    TableBlock,
    TextRun,
)

__all__ = [
    "MISSING_FIGURE",
    "DeckContext",
    "build_deck",
    "deck_date",
    "is_overdue",
    "pack_citation_label",
    "slide_order",
]

REVIEW_TAG: Final = "DRAFT FOR REVIEW"
COVER_MARKING: Final = f"Confidential{SEPARATOR}Pre-read"
APPROVED_TEXT: Final = "Approved"
DONE_TEXT: Final = "Done"
OPEN_TEXT: Final = "Open"
OVERDUE_TEXT: Final = "Overdue"

FIXED_TITLES: Final = {
    SlideKind.AGENDA: "Agenda and decisions sought",
    SlideKind.READ_BACK: "Read-back",
    SlideKind.DIVIDER: "Appendix",
}
AGENDA_LABELS: Final = {
    SlideKind.EXECUTIVE_SUMMARY: "Executive summary",
    SlideKind.DECISIONS: "Decisions required",
    SlideKind.MILESTONES: "Milestones vs baseline",
    SlideKind.BUDGET: "Budget and forecast",
    SlideKind.RISKS: "Top risks and issues",
    SlideKind.CHANGE_REQUESTS: "Change requests",
    SlideKind.BENEFITS: "Benefits and KPIs",
    SlideKind.ACTIONS: "Previous actions and next period",
    SlideKind.READ_BACK: "Read-back",
    SlideKind.APPENDIX: "Appendix",
}
"""How the Agenda names each section; decision detail slides fall under Decisions."""
NO_FOOTER: Final = frozenset({SlideKind.COVER, SlideKind.DIVIDER})
SO_WHAT: Final = "So what"
NEXT_PERIOD: Final = "Next period"
FOR_AWARENESS: Final = "For awareness"
RISK_HEADER: Final = ("Risk ID", "Risk", "Score", "Mitigation", "Owner", "Ask")


@dataclass(frozen=True)
class DeckContext:
    """What the deck needs besides the pack: names, run and dates, all from code and config.

    Attributes:
        program_id: The Program's ID from its config; it names the pre-read file.
        program_name: The Program's name from its config.
        run_id: The Weekly Run the pack reports.
        as_of: The date the Program data is as of.
        meeting_date: The SteerCo meeting date; actions due before it and open are overdue.
        reporting_week: The Program week reported.
    """

    program_id: str
    program_name: str
    run_id: str
    as_of: date
    meeting_date: date
    reporting_week: int


def is_overdue(action: PreviousAction, meeting_date: date) -> bool:
    """Whether ``action`` is still open and was due before ``meeting_date``."""
    return not action.done and action.due_date < meeting_date


def slide_order(pack: SteercoPack, context: DeckContext) -> tuple[SlideKind, ...]:
    """Return the slide kinds of ``pack`` in FR-18 order, with the drop and move rules."""
    overdue = any(is_overdue(action, context.meeting_date) for action in pack.previous_actions)
    middle = [
        SlideKind.EXECUTIVE_SUMMARY,
        SlideKind.DECISIONS,
        *(SlideKind.DECISION_DETAIL for _ in pack.decisions),
        SlideKind.MILESTONES,
        SlideKind.BUDGET,
        SlideKind.RISKS,
        *((SlideKind.CHANGE_REQUESTS,) if pack.change_requests else ()),
        SlideKind.BENEFITS,
    ]
    actions = [SlideKind.ACTIONS]
    return (
        SlideKind.COVER,
        SlideKind.AGENDA,
        *(actions if overdue else ()),
        *middle,
        *(() if overdue else actions),
        SlideKind.READ_BACK,
        SlideKind.DIVIDER,
        SlideKind.APPENDIX,
    )


# --- slides ---


def _cover(context: DeckContext) -> SlideView:
    line = f"{deck_date(context.meeting_date)}{SEPARATOR}Reporting week {context.reporting_week}"
    return SlideView(
        SlideKind.COVER,
        Layout.COVER,
        (TextRun(RunKind.TEXT, f"Steering Committee: {context.program_name}"),),
        body=(text_paragraph(line),),
        tag=REVIEW_TAG,
        marking=COVER_MARKING,
    )


def _fixed(kind: SlideKind, layout: Layout) -> SlideView:
    return SlideView(kind, layout, (TextRun(RunKind.TEXT, FIXED_TITLES[kind]),))


def _agenda(pack: SteercoPack, order: Iterable[SlideKind], values: DeckValues) -> SlideView:
    items = tuple(text_paragraph(AGENDA_LABELS[kind]) for kind in order if kind in AGENDA_LABELS)
    sought = tuple(values.claim(decision.question, bullet=True) for decision in pack.decisions)
    return replace(
        _fixed(SlideKind.AGENDA, Layout.TEXT_AND_BOX),
        body=tuple(replace(item, bullet=True) for item in items),
        box=Box("Decisions sought", sought or (text_paragraph(NO_DECISIONS_TEXT),)),
    )


def _executive_summary(pack: SteercoPack, values: DeckValues) -> SlideView:
    summary = pack.executive_summary
    table = TableBlock(
        header=("Subject", "Status"),
        rows=tuple((values.label(s), values.rag(s)) for s in summary.rag_subject_ids),
        weights=(3, 2),
    )
    has_table = bool(summary.rag_subject_ids)
    return SlideView(
        SlideKind.EXECUTIVE_SUMMARY,
        Layout.TEXT_AND_TABLE if has_table else Layout.TEXT,
        values.runs(summary.title),
        body=values.claims(summary.claims),
        table=table if has_table else None,
    )


def _milestones(pack: SteercoPack, values: DeckValues) -> SlideView:
    section = pack.milestones
    rows = tuple(
        (Paragraph(values.runs(row.name)), values.rag(row.milestone_id), values.claim(row.variance))
        for row in section.rows
    )
    return SlideView(
        SlideKind.MILESTONES,
        Layout.TABLE_AND_BOX,
        values.runs(section.title),
        table=TableBlock(("Milestone", "Status", "Against baseline"), rows, (3, 2, 4)),
        box=Box(SO_WHAT, values.claims(section.so_what)),
    )


def _budget(pack: SteercoPack, values: DeckValues) -> SlideView:
    section = pack.budget
    rows = tuple(
        (Paragraph(values.runs(row.line)), values.claim(row.figure)) for row in section.rows
    )
    return SlideView(
        SlideKind.BUDGET,
        Layout.TABLE_AND_BOX,
        values.runs(section.title),
        table=TableBlock(("Line", "Figure"), rows, (1, 1), numeric_columns=(1,)),
        box=Box(SO_WHAT, values.claims(section.so_what)),
    )


def _risk_row(row: RiskRow, values: DeckValues) -> tuple[Cell, ...]:
    mitigation = Paragraph(()) if row.mitigation is None else values.claim(row.mitigation)
    ask = text_paragraph(FOR_AWARENESS) if row.ask is None else values.claim(row.ask)
    return (
        text_paragraph(row.risk_id),
        values.claim(row.description),
        values.value(OverrideKind.RISK_SCORE, row.risk_id, SCORE_PLACEHOLDER),
        mitigation,
        values.owner(row.owner),
        ask,
    )


def _risks(pack: SteercoPack, values: DeckValues) -> SlideView:
    section = pack.risks
    rows = tuple(
        _risk_row(row, values) for row in section.rows if not values.false_positive(row.risk_id)
    )
    return SlideView(
        SlideKind.RISKS,
        Layout.TABLE_AND_BOX,
        values.runs(section.title),
        table=TableBlock(RISK_HEADER, rows, (2, 4, 2, 3, 2, 3), numeric_columns=(2,)),
        box=Box(SO_WHAT, values.claims(section.so_what)),
    )


def _shown(row: ChangeRequestRow, values: DeckValues) -> bool:
    """Whether a change request row shows: not a CR Candidate dismissed as a false positive."""
    candidate = row.kind is ChangeRequestKind.CANDIDATE
    return not (candidate and values.false_positive(row.change_request_id))


def _cr_status(row: ChangeRequestRow, values: DeckValues) -> Paragraph:
    if row.kind is ChangeRequestKind.APPROVED:
        return text_paragraph(APPROVED_TEXT)
    return values.value(OverrideKind.CR_CANDIDATE, row.change_request_id, STATUS_PLACEHOLDER)


def _change_requests(pack: SteercoPack, values: DeckValues) -> SlideView:
    rows = tuple(
        (
            text_paragraph(row.change_request_id),
            values.claim(row.description),
            _cr_status(row, values),
        )
        for row in pack.change_requests
    )
    return SlideView(
        SlideKind.CHANGE_REQUESTS,
        Layout.TABLE,
        values.runs(pack.change_requests_title),
        table=TableBlock(("CR", "Change", "Status"), rows, (2, 7, 3)),
    )


def _action_status(action: PreviousAction, meeting_date: date) -> str:
    if action.done:
        return DONE_TEXT
    return OVERDUE_TEXT if is_overdue(action, meeting_date) else OPEN_TEXT


def _actions(pack: SteercoPack, context: DeckContext, values: DeckValues) -> SlideView:
    rows = tuple(
        (
            Paragraph(values.runs(action.description)),
            values.owner(action.owner),
            text_paragraph(deck_date(action.due_date)),
            text_paragraph(_action_status(action, context.meeting_date)),
        )
        for action in pack.previous_actions
    )
    return SlideView(
        SlideKind.ACTIONS,
        Layout.TABLE_AND_BOX,
        values.runs(pack.actions_title),
        table=TableBlock(("Previous action", "Owner", "Due", "Status"), rows, (5, 2, 2, 2)),
        box=Box(NEXT_PERIOD, values.claims(pack.next_period)),
    )


def _claim_slide(
    kind: SlideKind, title: str, claims: Iterable[PackClaim], values: DeckValues
) -> SlideView:
    return SlideView(kind, Layout.TEXT, values.runs(title), body=values.claims(claims))


def _slides(
    pack: SteercoPack, order: tuple[SlideKind, ...], context: DeckContext, values: DeckValues
) -> Iterator[SlideView]:
    details = iter(pack.decisions)
    builders = {
        SlideKind.COVER: lambda: _cover(context),
        SlideKind.AGENDA: lambda: _agenda(pack, order, values),
        SlideKind.EXECUTIVE_SUMMARY: lambda: _executive_summary(pack, values),
        SlideKind.DECISIONS: lambda: decisions_slide(pack, values),
        SlideKind.DECISION_DETAIL: lambda: decision_detail_slide(next(details), values),
        SlideKind.MILESTONES: lambda: _milestones(pack, values),
        SlideKind.BUDGET: lambda: _budget(pack, values),
        SlideKind.RISKS: lambda: _risks(pack, values),
        SlideKind.CHANGE_REQUESTS: lambda: _change_requests(pack, values),
        SlideKind.BENEFITS: lambda: _claim_slide(
            SlideKind.BENEFITS, pack.benefits.title, pack.benefits.claims, values
        ),
        SlideKind.ACTIONS: lambda: _actions(pack, context, values),
        SlideKind.READ_BACK: lambda: _fixed(SlideKind.READ_BACK, Layout.TITLE_ONLY),
        SlideKind.DIVIDER: lambda: _fixed(SlideKind.DIVIDER, Layout.DIVIDER),
        SlideKind.APPENDIX: lambda: _claim_slide(
            SlideKind.APPENDIX, pack.appendix.title, pack.appendix.claims, values
        ),
    }
    for kind in order:
        yield builders[kind]()


def _with_notes(
    slides: Iterable[SlideView], notes: Iterable[SlideNotes], values: DeckValues
) -> Iterator[SlideView]:
    """Each slide with its presenting notes, their fact tokens filled in."""
    sentences = {
        (slide.slide.value, slide.decision or 0): tuple(
            values.text(sentence) for sentence in slide.sentences
        )
        for slide in notes
    }
    details = 0
    for view in slides:
        detail = view.kind is SlideKind.DECISION_DETAIL
        yield replace(view, notes=sentences.get((view.kind.value, details if detail else 0), ()))
        details += detail


def build_deck(  # noqa: PLR0913, PLR0917  # the pack, its notes and where each value comes from
    pack: SteercoPack,
    registry: FactRegistry,
    state: EffectiveState,
    claims: ClaimIndex,
    context: DeckContext,
    notes: Iterable[SlideNotes] = (),
) -> SteercoDeck:
    """Return the ordered deck view of ``pack`` with every value filled in by code.

    Args:
        pack: The structured pack (the Pack writer's output).
        registry: The run's Fact Registry; fact tokens show its values.
        state: The run's effective state; statuses and scores come from it.
        claims: The run's unverified Claims.
        context: Program name, run, dates and week.
        notes: The presenting notes, shown as each slide's speaker notes.
    """
    values = DeckValues(registry, state, claims)
    visible = tuple(row for row in pack.change_requests if _shown(row, values))
    pack = pack.model_copy(update={"change_requests": visible})
    order = slide_order(pack, context)
    source = f"Source: Weekly Run {context.run_id}, Program data as of {deck_date(context.as_of)}"
    noted = _with_notes(_slides(pack, order, context, values), notes, values)
    slides = tuple(
        slide
        if slide.kind in NO_FOOTER
        else replace(slide, footer=Footer(source, str(page)), section=SECTION_LABELS[slide.kind])
        for page, slide in enumerate(noted, start=1)
    )
    return SteercoDeck(title=f"Steering Committee: {context.program_name}", slides=slides)
