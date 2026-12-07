"""The decision slides of the SteerCo deck: the summary table and one detail slide each (FR-19).

The summary table has one row per decision sought (question, options, recommendation, owner,
deadline), or one row saying none is sought. A detail slide puts the question above a table
of the options side by side (rows Cost, Timeline and Risk) and a "Draft recommendation" box:
the recommendation, the owner, the deadline, the cost of delay and the approval sentence.
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.steerco_pack import Decision, SteercoPack
from delivery_copilot.domain.steerco_deck_values import (
    DeckValues,
    text_paragraph,
)
from delivery_copilot.domain.steerco_deck_view import (
    Box,
    Cell,
    Layout,
    Paragraph,
    RunKind,
    SlideKind,
    SlideView,
    TableBlock,
    TextRun,
)

NO_DECISIONS_TEXT: Final = "No decisions are sought this period"
DRAFT_RECOMMENDATION: Final = "Draft recommendation"
OWNER_LABEL: Final = "Owner: "
DECIDE_BY_LABEL: Final = "Decide by "
COST_OF_DELAY_LABEL: Final = "Cost of delay: "
SUMMARY_HEADER: Final = ("Decision sought", "Options", "Recommendation", "Owner", "Deadline")


def _summary_row(decision: Decision, values: DeckValues) -> tuple[Cell, ...]:
    return (
        values.claim(decision.question),
        Paragraph(values.runs(", ".join(option.name for option in decision.options))),
        values.claim(decision.recommendation),
        values.owner(decision.owner),
        Paragraph(values.runs(decision.deadline)),
    )


def decisions_slide(pack: SteercoPack, values: DeckValues) -> SlideView:
    """The Decisions required slide: a full-width table of the decisions sought."""
    rows = tuple(_summary_row(decision, values) for decision in pack.decisions)
    if not rows:
        empty = Paragraph(())
        rows = ((text_paragraph(NO_DECISIONS_TEXT), *(empty for _ in SUMMARY_HEADER[1:])),)
    return SlideView(
        SlideKind.DECISIONS,
        Layout.TABLE,
        values.runs(pack.decisions_title),
        table=TableBlock(SUMMARY_HEADER, rows, (4, 3, 4, 2, 2)),
    )


def _labelled(label: str, paragraph: Paragraph) -> Paragraph:
    """``paragraph`` with ``label`` in front, joined to a leading text run."""
    runs = paragraph.runs
    if runs and runs[0].kind is RunKind.TEXT:
        return Paragraph((TextRun(RunKind.TEXT, label + runs[0].text), *runs[1:]))
    return Paragraph((TextRun(RunKind.TEXT, label), *runs))


def decision_detail_slide(decision: Decision, values: DeckValues) -> SlideView:
    """A decision's detail slide: options side by side and the draft recommendation."""
    options = decision.options
    rows = (
        (text_paragraph("Cost"), *(values.claim(option.cost) for option in options)),
        (text_paragraph("Timeline"), *(values.claim(option.timeline) for option in options)),
        (text_paragraph("Risk"), *(values.claim(option.risk) for option in options)),
    )
    recommendation = (
        values.claim(decision.recommendation),
        _labelled(OWNER_LABEL, values.owner(decision.owner)),
        _labelled(DECIDE_BY_LABEL, Paragraph(values.runs(decision.deadline))),
        _labelled(COST_OF_DELAY_LABEL, values.claim(decision.cost_of_delay)),
        Paragraph(values.runs(decision.approval)),
    )
    return SlideView(
        SlideKind.DECISION_DETAIL,
        Layout.TABLE_AND_BOX_HALVES,
        values.runs(decision.title),
        body=(values.claim(decision.question),),
        table=TableBlock(
            ("", *(values.text(option.name) for option in options)),
            rows,
            (2, *(3 for _ in options)),
        ),
        box=Box(DRAFT_RECOMMENDATION, recommendation, emphasis=True),
    )
