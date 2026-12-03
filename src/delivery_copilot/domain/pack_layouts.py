"""The SteerCo Pack's drawable layouts: resolved text, RAG marks, tables, options.

Built by :func:`delivery_copilot.domain.pack_view.build_pack_view`; the pptx adapter only draws
them. Every string here is final: no fact token, no RAG subject ID left to resolve.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date
from enum import StrEnum

from delivery_copilot.domain.pack import SlideKind


class RagMark(StrEnum):
    """A RAG Status as drawn: a coloured dot and its word."""

    GREEN = "Green"
    AMBER = "Amber"
    RED = "Red"
    CANNOT_ASSESS = "Cannot assess"


@dataclass(frozen=True)
class TextView:
    """Resolved text and, in the review variant, the labels of its Citations."""

    text: str
    citations: str = ""


@dataclass(frozen=True)
class CoverLayout:
    """The cover: Program, meeting and date."""

    title: str
    subtitle: str
    date_line: str


@dataclass(frozen=True)
class ListColumn:
    """A headed list."""

    heading: str
    items: tuple[TextView, ...]


@dataclass(frozen=True)
class ListLayout:
    """One or more headed lists side by side."""

    columns: tuple[ListColumn, ...]


@dataclass(frozen=True)
class StatusCardView:
    """One status on the Executive summary."""

    label: str
    rag: RagMark
    reason: TextView


@dataclass(frozen=True)
class StatusLayout:
    """Status cards over up to three key messages."""

    cards: tuple[StatusCardView, ...]
    messages: tuple[TextView, ...]


@dataclass(frozen=True)
class CellView:
    """A table cell; a status cell carries a RAG mark."""

    text: TextView
    rag: RagMark | None = None


@dataclass(frozen=True)
class TableLayout:
    """A table with relative column widths, optionally followed by a headed list."""

    headers: tuple[str, ...]
    widths: tuple[int, ...]
    rows: tuple[tuple[CellView, ...], ...]
    row_lines: tuple[int, ...] = ()
    """Estimated lines of each row, so the renderer sizes rows as the view budgeted them."""
    list_heading: str = ""
    list_items: tuple[TextView, ...] = ()


@dataclass(frozen=True)
class OptionView:
    """One option of a decision."""

    name: str
    cost: TextView
    timeline: TextView
    risk: TextView
    recommended: bool


@dataclass(frozen=True)
class OptionsLayout:
    """A decision detail: options side by side, deadline, cost of delay, approval sentence."""

    question: TextView
    options: tuple[OptionView, ...]
    deadline: str
    cost_of_delay: TextView
    approval: TextView


@dataclass(frozen=True)
class EmptyLayout:
    """A slide with its title only (Read-back)."""


Layout = CoverLayout | ListLayout | StatusLayout | TableLayout | OptionsLayout | EmptyLayout


@dataclass(frozen=True)
class SlideView:
    """One slide: kind, section label, action title, layout, page number and footer."""

    kind: SlideKind
    section: str
    title: TextView
    layout: Layout
    page: int
    footer: str | None

    def texts(self) -> tuple[TextView, ...]:
        """Every text on the slide that may carry Citations, title first."""
        return (self.title, *_layout_texts(self.layout))


@dataclass(frozen=True)
class PackView:
    """The pack's slides in order."""

    slides: tuple[SlideView, ...]


def _layout_texts(layout: Layout) -> Iterator[TextView]:
    if isinstance(layout, ListLayout):
        for column in layout.columns:
            yield from column.items
    elif isinstance(layout, StatusLayout):
        yield from (card.reason for card in layout.cards)
        yield from layout.messages
    elif isinstance(layout, TableLayout):
        yield from (cell.text for row in layout.rows for cell in row)
        yield from layout.list_items
    elif isinstance(layout, OptionsLayout):
        yield from (layout.question, layout.cost_of_delay, layout.approval)
        for option in layout.options:
            yield from (option.cost, option.timeline, option.risk)


def date_text(day: date) -> str:
    """A date as slides show it: ``6 Mar 2026``."""
    return f"{day.day} {day:%b %Y}"
