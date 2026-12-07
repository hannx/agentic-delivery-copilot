"""The SteerCo deck view: ordered slides of styled text runs, ready to draw (FR-18 to FR-20).

The view is built by code (:mod:`delivery_copilot.domain.steerco_deck`) and drawn by the pptx
adapter, which only places and styles what it is given: every value, the slide order, the
page numbers and the footers are decided here. A slide's text is a sequence of
:class:`TextRun`; the run's kind decides its style (a Citation is its own run so finalisation
can move it to the speaker notes, Story 5.7).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from delivery_contracts.answer_key import RagStatus


class RunKind(StrEnum):
    """What a run of text is; the adapter styles each kind as the visual standard says."""

    TEXT = "text"
    CITATION = "citation"
    PLACEHOLDER = "placeholder"
    UNVERIFIED = "unverified"
    REVIEW_NOTE = "review_note"


@dataclass(frozen=True)
class TextRun:
    """A piece of text with one style."""

    kind: RunKind
    text: str


@dataclass(frozen=True)
class Paragraph:
    """A paragraph of runs; a bullet paragraph is drawn with a bullet."""

    runs: tuple[TextRun, ...]
    bullet: bool = False

    @property
    def text(self) -> str:
        """The paragraph's text, all runs joined."""
        return "".join(run.text for run in self.runs)


@dataclass(frozen=True)
class RagChip:
    """A RAG status: a dot in its colour beside its words, then any review note.

    Attributes:
        label: The effective status in words, e.g. ``Off track`` or ``Cannot assess``.
        status: The RAG Status that picks the dot's colour; None for a status with no dot.
        notes: Review-only runs after the label, e.g. the copilot's original.
    """

    label: str
    status: RagStatus | None
    notes: tuple[TextRun, ...] = ()


type Cell = Paragraph | RagChip
"""One table cell: a paragraph of runs, or a status chip."""


@dataclass(frozen=True)
class TableBlock:
    """A table: a header row, body rows, each column's relative width, its number columns.

    Attributes:
        header: The column headings.
        rows: The body rows, one cell per column.
        weights: Each column's relative width.
        numeric_columns: The indexes of the columns that hold numbers, drawn right-aligned.
    """

    header: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    weights: tuple[int, ...]
    numeric_columns: tuple[int, ...] = ()


@dataclass(frozen=True)
class Box:
    """A side box under a heading: the "so what", a recommendation or next period.

    Attributes:
        heading: The box's heading.
        paragraphs: Its paragraphs.
        emphasis: Whether the heading is drawn in the accent colour (the recommendation).
    """

    heading: str
    paragraphs: tuple[Paragraph, ...]
    emphasis: bool = False


@dataclass(frozen=True)
class Footer:
    """A content slide's footer: source and as-of date left, page number right."""

    source: str
    page: str


class SlideKind(StrEnum):
    """Which FR-18 section a slide is."""

    COVER = "cover"
    AGENDA = "agenda"
    EXECUTIVE_SUMMARY = "executive_summary"
    DECISIONS = "decisions"
    DECISION_DETAIL = "decision_detail"
    MILESTONES = "milestones"
    BUDGET = "budget"
    RISKS = "risks"
    CHANGE_REQUESTS = "change_requests"
    BENEFITS = "benefits"
    ACTIONS = "actions"
    READ_BACK = "read_back"
    DIVIDER = "divider"
    APPENDIX = "appendix"


SECTION_LABELS: Final = {
    SlideKind.AGENDA: "Agenda",
    SlideKind.EXECUTIVE_SUMMARY: "Executive summary",
    SlideKind.DECISIONS: "Decisions",
    SlideKind.DECISION_DETAIL: "Decision",
    SlideKind.MILESTONES: "Schedule",
    SlideKind.BUDGET: "Budget",
    SlideKind.RISKS: "Risks and issues",
    SlideKind.CHANGE_REQUESTS: "Change requests",
    SlideKind.BENEFITS: "Benefits",
    SlideKind.ACTIONS: "Actions",
    SlideKind.READ_BACK: "Read-back",
    SlideKind.APPENDIX: "Appendix",
}
"""The section label (tracker) above each content slide's title, in sentence case; the
adapter draws it in capitals. The Cover and the divider have none."""


class Layout(StrEnum):
    """Where a slide's blocks sit on the 12-column grid."""

    COVER = "cover"
    DIVIDER = "divider"
    TITLE_ONLY = "title_only"
    TEXT = "text"
    """Paragraphs on 12 columns."""
    TABLE = "table"
    """A table on 12 columns."""
    TABLE_AND_BOX = "table_and_box"
    """A table on 8 columns and a box on 4."""
    TABLE_AND_BOX_HALVES = "table_and_box_halves"
    """A table on 6 columns and a box on 6 (option comparisons)."""
    TEXT_AND_BOX = "text_and_box"
    """Paragraphs on 8 columns and a box on 4."""
    TEXT_AND_TABLE = "text_and_table"
    """Paragraphs on 8 columns and a table on 4."""


@dataclass(frozen=True)
class SlideView:
    """One slide: its kind, layout, title runs and blocks.

    Attributes:
        kind: The FR-18 section.
        layout: Where its blocks sit.
        title: The action title (or the cover or divider title) as runs.
        body: Paragraphs of the body block; on the cover, the line under the title.
        table: The table, if the layout has one.
        box: The side box, if the layout has one.
        footer: The footer of a content slide; None on the cover and divider.
        tag: A review tag on the cover, e.g. ``DRAFT FOR REVIEW``.
        notes: The speaker notes, one paragraph each; none on the Read-back and divider.
        section: The section label above the title; None on the cover and divider.
        marking: The cover's handling marking, e.g. ``Confidential · Pre-read``; kept on
            the final pack and the send copy.
    """

    kind: SlideKind
    layout: Layout
    title: tuple[TextRun, ...]
    body: tuple[Paragraph, ...] = ()
    table: TableBlock | None = None
    box: Box | None = None
    footer: Footer | None = None
    tag: str | None = None
    notes: tuple[str, ...] = ()
    section: str | None = None
    marking: str | None = None

    @property
    def title_text(self) -> str:
        """The title, all runs joined."""
        return "".join(run.text for run in self.title)


@dataclass(frozen=True)
class SteercoDeck:
    """The ordered slides of a SteerCo Pack and the deck's document title."""

    title: str
    slides: tuple[SlideView, ...]
