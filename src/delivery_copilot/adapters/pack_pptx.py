"""The SteerCo Pack pptx renderer (python-pptx 1.0.x behind PackArtifactPort, Story 5.2).

It draws a :class:`PackView` on the fictional template of :mod:`pptx_theme` and decides
nothing: order, values, RAG Statuses, page numbers, footers and Citations all come from the
view. Text is set as plain runs, never interpreted. Shapes carry fixed names (``Title``,
``Footer``, ``Page number``, ``RAG <n>``) so tests and later stories can find them.
"""

from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.dml.fill import FillFormat
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.shapes.autoshape import Shape
from pptx.shapes.shapetree import SlideShapes
from pptx.slide import Slide
from pptx.text.text import TextFrame, _Paragraph
from pptx.util import Emu, Length

from delivery_copilot.adapters import pptx_theme as t
from delivery_copilot.domain.pack_layouts import (
    CellView,
    CoverLayout,
    EmptyLayout,
    ListLayout,
    OptionsLayout,
    PackView,
    SlideView,
    StatusLayout,
    TableLayout,
    TextView,
)

_BLANK_LAYOUT = 6
"""The default template's blank slide layout."""
_DOT = "\N{BLACK CIRCLE} "
_RECOMMENDED = "Draft recommendation"


_FROM_HEX: Callable[[str], RGBColor] = RGBColor.from_string
"""python-pptx leaves some methods unannotated; typed handles keep mypy --strict meaningful."""


def _rgb(hex_colour: str) -> RGBColor:
    return _FROM_HEX(hex_colour)


def _new_paragraph(frame: TextFrame) -> _Paragraph:
    add: Callable[[], _Paragraph] = frame.add_paragraph
    return add()


def _solid(fill: FillFormat) -> None:
    solid: Callable[[], None] = fill.solid
    solid()


Box = tuple[int, int, int, int]
"""Left, top, width, height in EMU."""


def _box(shapes: SlideShapes, name: str, box: Box) -> TextFrame:
    left, top, width, height = box
    shape = shapes.add_textbox(Emu(left), Emu(top), Emu(width), Emu(height))
    shape.name = name
    frame: TextFrame = shape.text_frame
    frame.word_wrap = True
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(frame, side, Emu(0))
    return frame


@dataclass(frozen=True)
class _Style:
    """How a run of text looks."""

    size: Length = t.BODY_SIZE
    colour: str = t.BODY
    font: str = t.BODY_FONT
    bold: bool = False


_BODY = _Style()
_TABLE = _Style(size=t.TABLE_SIZE)
_SMALL_MUTED = _Style(size=t.SMALL_SIZE, colour=t.MUTED)
_LABEL = _Style(size=t.SECTION_SIZE, colour=t.MUTED, bold=True)
_NAVY_BOLD = _Style(colour=t.NAVY, bold=True)
_BULLET = _Style(colour=t.ACCENT)


def _run(paragraph: _Paragraph, text: str, style: _Style = _BODY) -> None:
    run = paragraph.add_run()
    run.text = text
    run.font.name = style.font
    run.font.size = style.size
    run.font.bold = style.bold
    run.font.color.rgb = _rgb(style.colour)


def _text(paragraph: _Paragraph, view: TextView, style: _Style = _BODY) -> None:
    """Write resolved text, then its Citations small and grey (review variant only)."""
    _run(paragraph, view.text, style)
    if view.citations:
        _run(paragraph, f"  [{view.citations}]", _SMALL_MUTED)


def _first(frame: TextFrame) -> _Paragraph:
    return frame.paragraphs[0]


def _paragraph(frame: TextFrame) -> _Paragraph:
    """The first paragraph while it is empty, else a new one."""
    first = frame.paragraphs[0]
    return first if not first.runs and len(frame.paragraphs) == 1 else _new_paragraph(frame)


def _bar(shapes: SlideShapes, name: str, box: Box, colour: str) -> Shape:
    left, top, width, height = box
    shape = shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(left), Emu(top), Emu(width), Emu(height))
    shape.name = name
    _solid(shape.fill)
    shape.fill.fore_color.rgb = _rgb(colour)
    shape.line.fill.background()
    shape.shadow.inherit = False
    return shape


def _rag_dot(shapes: SlideShapes, name: str, left: Length, top: Length, rag: str) -> None:
    size = t.DOT_SIZE
    dot = shapes.add_shape(MSO_SHAPE.OVAL, left, Emu(top + size // 2), size, size)
    dot.name = name
    _solid(dot.fill)
    dot.fill.fore_color.rgb = _rgb(t.RAG_COLOURS[rag])
    dot.line.fill.background()
    dot.shadow.inherit = False


def _cover(slide: Slide, layout: CoverLayout) -> None:
    shapes = slide.shapes
    _bar(shapes, "Background", (Emu(0), Emu(0), t.SLIDE_WIDTH, t.SLIDE_HEIGHT), t.NAVY)
    brand = _box(shapes, "Brand", (t.MARGIN, t.SECTION_TOP + t.GAP, t.CONTENT_WIDTH, t.LINE_HEIGHT))
    _run(_first(brand), t.BRAND.upper(), _Style(t.SECTION_SIZE, t.LIGHT_ACCENT, bold=True))
    top = t.COVER_TITLE_TOP
    title = _box(shapes, "Title", (t.MARGIN, top, t.CONTENT_WIDTH, t.TITLE_HEIGHT))
    _run(_first(title), layout.title, _Style(t.COVER_TITLE_SIZE, t.WHITE, t.TITLE_FONT))
    sub_top = Emu(top + t.TITLE_HEIGHT + t.GAP)
    subtitle = _box(shapes, "Subtitle", (t.MARGIN, sub_top, t.CONTENT_WIDTH, t.LINE_HEIGHT * 2))
    _run(_first(subtitle), layout.subtitle, _Style(t.TITLE_SIZE, t.LIGHT_ACCENT))
    _run(_new_paragraph(subtitle), layout.date_line, _Style(colour=t.WHITE))


def _heading(slide: Slide, view: SlideView) -> None:
    shapes = slide.shapes
    section = _box(shapes, "Section", (t.MARGIN, t.SECTION_TOP, t.CONTENT_WIDTH, t.LINE_HEIGHT))
    _run(_first(section), view.section.upper(), _Style(t.SECTION_SIZE, t.ACCENT, bold=True))
    title = _box(shapes, "Title", (t.MARGIN, t.TITLE_TOP, t.CONTENT_WIDTH, t.TITLE_HEIGHT))
    title.vertical_anchor = MSO_ANCHOR.BOTTOM
    _text(_first(title), view.title, _Style(t.TITLE_SIZE, t.NAVY, t.TITLE_FONT))
    _bar(shapes, "Rule", (t.MARGIN, t.RULE_TOP, t.CONTENT_WIDTH, t.RULE_HAIRLINE), t.NAVY)


def _footer(slide: Slide, view: SlideView) -> None:
    if view.footer is None:
        return
    width = Emu(t.CONTENT_WIDTH - t.ROW_HEIGHT * 2)
    footer = _box(slide.shapes, "Footer", (t.MARGIN, t.FOOTER_TOP, width, t.LINE_HEIGHT))
    _run(_first(footer), view.footer, _SMALL_MUTED)
    left = Emu(t.MARGIN + width)
    box = (left, t.FOOTER_TOP, Emu(t.ROW_HEIGHT * 2), t.LINE_HEIGHT)
    page = _box(slide.shapes, "Page number", box)
    _first(page).alignment = PP_ALIGN.RIGHT
    _run(_first(page), str(view.page), _SMALL_MUTED)


def _columns(count: int) -> tuple[Length, list[Length]]:
    """Width of each of ``count`` columns across the body, and their left edges."""
    width = Emu((t.CONTENT_WIDTH - t.GAP * (count - 1)) // count)
    return width, [Emu(t.MARGIN + i * (width + t.GAP)) for i in range(count)]


def _list(slide: Slide, layout: ListLayout) -> None:
    width, lefts = _columns(len(layout.columns))
    height = Emu(t.BODY_BOTTOM - t.BODY_TOP)
    for number, (column, left) in enumerate(zip(layout.columns, lefts, strict=True)):
        frame = _box(slide.shapes, f"List {number}", (left, t.BODY_TOP, width, height))
        if column.heading:
            _run(_paragraph(frame), column.heading.upper(), _LABEL)
        for item in column.items:
            paragraph = _paragraph(frame)
            paragraph.space_before = t.SMALL_SIZE
            _run(paragraph, "\N{BULLET} ", _BULLET)
            _text(paragraph, item)


def _status(slide: Slide, layout: StatusLayout) -> None:
    shapes = slide.shapes
    width, lefts = _columns(max(len(layout.cards), 1))
    for number, (card, left) in enumerate(zip(layout.cards, lefts, strict=False)):
        _bar(shapes, f"Card rule {number}", (left, t.BODY_TOP, width, t.RULE_THIN), t.RULE)
        top = Emu(t.BODY_TOP + t.GAP // 2)
        label = _box(shapes, f"Card {number}", (left, top, width, t.LINE_HEIGHT))
        _run(_first(label), card.label, _NAVY_BOLD)
        status_top = Emu(top + t.LINE_HEIGHT)
        _rag_dot(shapes, f"RAG {number}", left, status_top, card.rag.value)
        dot_room = t.LINE_HEIGHT
        status_box = (Emu(left + dot_room), status_top, Emu(width - dot_room), t.LINE_HEIGHT)
        status = _box(shapes, f"Card status {number}", status_box)
        _run(_first(status), card.rag.value, _Style(bold=True))
        reason_top = Emu(status_top + t.LINE_HEIGHT)
        reason = _box(shapes, f"Card reason {number}", (left, reason_top, width, t.ROW_HEIGHT * 2))
        _text(_first(reason), card.reason, _Style(t.TABLE_SIZE, t.MUTED))
    messages_top = Emu(t.BODY_TOP + t.CARDS_HEIGHT)
    height = Emu(t.BODY_BOTTOM - messages_top)
    frame = _box(shapes, "Key messages", (t.MARGIN, messages_top, t.CONTENT_WIDTH, height))
    for number, message in enumerate(layout.messages, start=1):
        paragraph = _paragraph(frame)
        paragraph.space_before = t.SMALL_SIZE
        _run(paragraph, f"{number}   ", _Style(colour=t.ACCENT, font=t.TITLE_FONT, bold=True))
        _text(paragraph, message)


def _cell(cell_frame: TextFrame, view: CellView, *, header: bool = False) -> None:
    paragraph = cell_frame.paragraphs[0]
    if header:
        _run(paragraph, view.text.text.upper(), _Style(t.SMALL_SIZE, t.MUTED, bold=True))
        return
    if view.rag is not None:
        _run(paragraph, _DOT, _Style(t.TABLE_SIZE, t.RAG_COLOURS[view.rag.value]))
    _text(paragraph, view.text, _TABLE)


def _table(slide: Slide, layout: TableLayout) -> None:
    rows = len(layout.rows) + 1
    heights = [t.ROW_HEIGHT, *(t.row_height(count) for count in layout.row_lines)]
    height = Emu(sum(heights))
    frame = slide.shapes.add_table(
        rows, len(layout.headers), t.MARGIN, t.BODY_TOP, t.CONTENT_WIDTH, height
    )
    frame.name = "Table"
    table = frame.table
    table.horz_banding = False
    for index, row_height in enumerate(heights):
        table.rows[index].height = Emu(row_height)
    total = sum(layout.widths)
    for index, weight in enumerate(layout.widths):
        table.columns[index].width = Emu(t.CONTENT_WIDTH * weight // total)
    header = tuple(CellView(TextView(text)) for text in layout.headers)
    for row_index, row in enumerate((header, *layout.rows)):
        for column, view in enumerate(row):
            cell = table.cell(row_index, column)
            _solid(cell.fill)
            cell.fill.fore_color.rgb = _rgb(t.HEADER_FILL if row_index == 0 else t.WHITE)
            _cell(cell.text_frame, view, header=row_index == 0)
    if layout.list_items:
        top = Emu(t.BODY_TOP + height + t.GAP)
        box = (t.MARGIN, top, t.CONTENT_WIDTH, Emu(t.BODY_BOTTOM - top))
        _list_under(slide, layout.list_heading, layout.list_items, box)


def _list_under(slide: Slide, heading: str, items: Sequence[TextView], box: Box) -> None:
    frame = _box(slide.shapes, "List under table", box)
    _run(_paragraph(frame), heading.upper(), _LABEL)
    for item in items:
        paragraph = _paragraph(frame)
        _run(paragraph, "\N{BULLET} ", _BULLET)
        _text(paragraph, item, _TABLE)


def _options(slide: Slide, layout: OptionsLayout) -> None:
    shapes = slide.shapes
    question_box = (t.MARGIN, t.BODY_TOP, t.CONTENT_WIDTH, t.LINE_HEIGHT * 2)
    question = _box(shapes, "Question", question_box)
    _text(_first(question), layout.question, _NAVY_BOLD)
    width, lefts = _columns(len(layout.options))
    top = Emu(t.BODY_TOP + t.ROW_HEIGHT * 2)
    for number, (option, left) in enumerate(zip(layout.options, lefts, strict=True)):
        colour, weight = (t.ACCENT, t.RULE_THICK) if option.recommended else (t.RULE, t.RULE_THIN)
        _bar(shapes, f"Option rule {number}", (left, top, width, weight), colour)
        if option.recommended:
            tag_box = (left, Emu(top + t.GAP // 2), width, t.LINE_HEIGHT)
            tag = _box(shapes, f"Option tag {number}", tag_box)
            _run(_first(tag), _RECOMMENDED, _Style(t.SECTION_SIZE, t.ACCENT, bold=True))
        body_top = Emu(top + t.LINE_HEIGHT + t.GAP // 2)
        frame = _box(shapes, f"Option {number}", (left, body_top, width, t.OPTION_HEIGHT))
        _run(_first(frame), option.name, _NAVY_BOLD)
        for label, text in (
            ("Cost", option.cost),
            ("Timeline", option.timeline),
            ("Risk", option.risk),
        ):
            paragraph = _new_paragraph(frame)
            paragraph.space_before = t.SMALL_SIZE
            _run(paragraph, f"{label}: ", _Style(t.TABLE_SIZE, t.MUTED, bold=True))
            _text(paragraph, text, _TABLE)
    ask_top = Emu(t.BODY_BOTTOM - t.ROW_HEIGHT * 2)
    _bar(shapes, "Ask rule", (t.MARGIN, ask_top, t.RULE_THICK, t.ROW_HEIGHT * 2), t.ACCENT)
    ask_box = (Emu(t.MARGIN + t.GAP), ask_top, Emu(t.CONTENT_WIDTH - t.GAP), t.ROW_HEIGHT * 2)
    ask = _box(shapes, "Ask", ask_box)
    _run(_first(ask), f"{layout.deadline}. ", _Style(t.TABLE_SIZE, t.NAVY, bold=True))
    _text(_first(ask), layout.cost_of_delay, _TABLE)
    _text(_new_paragraph(ask), layout.approval, _NAVY_BOLD)


def _body(slide: Slide, view: SlideView) -> None:
    layout = view.layout
    if isinstance(layout, CoverLayout):
        _cover(slide, layout)
        return
    _heading(slide, view)
    if isinstance(layout, ListLayout):
        _list(slide, layout)
    elif isinstance(layout, StatusLayout):
        _status(slide, layout)
    elif isinstance(layout, TableLayout):
        _table(slide, layout)
    elif isinstance(layout, OptionsLayout):
        _options(slide, layout)
    else:
        assert isinstance(layout, EmptyLayout)  # noqa: S101 - exhaustive over Layout


class PptxPackRenderer:
    """Draws the SteerCo Pack as a .pptx file (PackArtifactPort)."""

    def render_pack(self, view: PackView) -> bytes:
        """Return the .pptx file of ``view``, one slide per view slide, in order."""
        deck = Presentation()
        deck.slide_width = t.SLIDE_WIDTH
        deck.slide_height = t.SLIDE_HEIGHT
        blank = deck.slide_layouts[_BLANK_LAYOUT]
        for slide_view in view.slides:
            slide = deck.slides.add_slide(blank)
            _body(slide, slide_view)
            _footer(slide, slide_view)
        out = io.BytesIO()
        deck.save(out)
        return out.getvalue()
