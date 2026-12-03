"""The SteerCo Pack pptx renderer (python-pptx 1.0.x behind PackArtifactPort, Story 5.2).

It draws a :class:`PackView` in a :class:`PackStyle` (brand, fonts, colours; the approved
consulting standard by default) on the fixed geometry of :mod:`pptx_theme`, and decides
nothing: order, values, RAG Statuses, page numbers, footers and Citations all come from the
view. Every shape is drawn flat: no theme style, shadow or gradient. Text is set as plain runs,
never interpreted. Shapes carry fixed names (``Title``, ``Footer``, ``Page number``,
``RAG <n>``) so tests and later stories can find them.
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
from pptx.oxml.ns import qn
from pptx.shapes.autoshape import Shape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.shapes.shapetree import SlideShapes
from pptx.slide import Slide
from pptx.text.text import TextFrame, _Paragraph
from pptx.util import Emu, Length

from delivery_contracts.pack_style import PackStyle
from delivery_copilot.adapters import pptx_theme as t
from delivery_copilot.domain.pack_layouts import (
    CellView,
    CoverLayout,
    EmptyLayout,
    ListLayout,
    OptionsLayout,
    PackView,
    RagMark,
    SlideView,
    StatusLayout,
    TableLayout,
    TextView,
)

_BLANK_LAYOUT = 6
"""The default template's blank slide layout."""
_DOT = "\N{BLACK CIRCLE} "
_RECOMMENDED = "Draft recommendation"
_NO_STYLE_NO_GRID = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
"""Office's built-in table style without fills or borders, so only the pack style shows."""

_FROM_HEX: Callable[[str], RGBColor] = RGBColor.from_string
"""python-pptx leaves some methods unannotated; typed handles keep mypy --strict meaningful."""


def _rgb(hex_colour: str) -> RGBColor:
    return _FROM_HEX(hex_colour)


def _new_paragraph(frame: TextFrame) -> _Paragraph:
    add: Callable[[], _Paragraph] = frame.add_paragraph
    return add()


def _solid(fill: FillFormat, colour: str) -> None:
    solid: Callable[[], None] = fill.solid
    solid()
    fill.fore_color.rgb = _rgb(colour)


Box = tuple[int, int, int, int]
"""Left, top, width, height in EMU."""


@dataclass(frozen=True)
class _Run:
    """How a run of text looks."""

    size: Length
    colour: str
    font: str
    bold: bool = False


@dataclass(frozen=True)
class _Palette:
    """The run looks of one :class:`PackStyle`."""

    style: PackStyle

    def run(
        self,
        size: Length = t.BODY_SIZE,
        colour: str = "",
        *,
        title: bool = False,
        bold: bool = False,
    ) -> _Run:
        fonts = self.style.fonts
        return _Run(
            size, colour or self.style.colours.text, fonts.title if title else fonts.body, bold
        )

    @property
    def body(self) -> _Run:
        return self.run()

    @property
    def table(self) -> _Run:
        return self.run(t.TABLE_SIZE)

    @property
    def small(self) -> _Run:
        return self.run(t.SMALL_SIZE, self.style.colours.muted)

    @property
    def label(self) -> _Run:
        return self.run(t.SECTION_SIZE, self.style.colours.muted, bold=True)

    @property
    def strong(self) -> _Run:
        return self.run(colour=self.style.colours.primary, bold=True)

    @property
    def bullet(self) -> _Run:
        return self.run(colour=self.style.colours.accent)

    def rag(self, mark: RagMark) -> str:
        rag = self.style.rag
        return {
            RagMark.GREEN: rag.green,
            RagMark.AMBER: rag.amber,
            RagMark.RED: rag.red,
            RagMark.CANNOT_ASSESS: rag.cannot_assess,
        }[mark]


def _box(shapes: SlideShapes, name: str, box: Box) -> TextFrame:
    left, top, width, height = box
    shape = shapes.add_textbox(Emu(left), Emu(top), Emu(width), Emu(height))
    shape.name = name
    frame: TextFrame = shape.text_frame
    frame.word_wrap = True
    for side in ("margin_left", "margin_right", "margin_top", "margin_bottom"):
        setattr(frame, side, Emu(0))
    return frame


def _put(paragraph: _Paragraph, text: str, look: _Run) -> None:
    run = paragraph.add_run()
    run.text = text
    run.font.name = look.font
    run.font.size = look.size
    run.font.bold = look.bold
    run.font.color.rgb = _rgb(look.colour)


def _text(paragraph: _Paragraph, view: TextView, look: _Run, p: _Palette) -> None:
    """Write resolved text, then its Citations small and grey (review variant only)."""
    _put(paragraph, view.text, look)
    if view.citations:
        _put(paragraph, f"  [{view.citations}]", p.small)


def _first(frame: TextFrame) -> _Paragraph:
    return frame.paragraphs[0]


def _paragraph(frame: TextFrame) -> _Paragraph:
    """The first paragraph while it is empty, else a new one."""
    first = frame.paragraphs[0]
    return first if not first.runs and len(frame.paragraphs) == 1 else _new_paragraph(frame)


def _flat(shape: Shape, colour: str) -> None:
    """Fill ``shape`` with ``colour``, no outline, and drop its theme style.

    python-pptx gives every auto shape a ``p:style`` that points at the theme's effects;
    PowerPoint and LibreOffice draw those as a shadow and a gradient. Removing it keeps the
    shape exactly as set here.
    """
    _solid(shape.fill, colour)
    shape.line.fill.background()
    element = shape._element
    theme_style = element.find(qn("p:style"))
    if theme_style is not None:
        element.remove(theme_style)


def _bar(shapes: SlideShapes, name: str, box: Box, colour: str) -> Shape:
    left, top, width, height = box
    shape = shapes.add_shape(MSO_SHAPE.RECTANGLE, Emu(left), Emu(top), Emu(width), Emu(height))
    shape.name = name
    _flat(shape, colour)
    return shape


def _rag_dot(shapes: SlideShapes, name: str, top_left: tuple[int, int], colour: str) -> None:
    left, top = top_left
    size = t.DOT_SIZE
    dot = shapes.add_shape(MSO_SHAPE.OVAL, Emu(left), Emu(top + size // 2), size, size)
    dot.name = name
    _flat(dot, colour)


def _cover(slide: Slide, layout: CoverLayout, p: _Palette) -> None:
    shapes, colours = slide.shapes, p.style.colours
    _bar(shapes, "Background", (0, 0, t.SLIDE_WIDTH, t.SLIDE_HEIGHT), colours.primary)
    if p.style.brand:
        box = (t.MARGIN, t.SECTION_TOP + t.GAP, t.CONTENT_WIDTH, t.LINE_HEIGHT)
        brand = _box(shapes, "Brand", box)
        _put(
            _first(brand),
            p.style.brand.upper(),
            p.run(t.SECTION_SIZE, colours.accent_light, bold=True),
        )
    top = t.COVER_TITLE_TOP
    title = _box(shapes, "Title", (t.MARGIN, top, t.CONTENT_WIDTH, t.TITLE_HEIGHT))
    _put(_first(title), layout.title, p.run(t.COVER_TITLE_SIZE, colours.cover_text, title=True))
    sub_top = Emu(top + t.TITLE_HEIGHT + t.GAP)
    subtitle = _box(shapes, "Subtitle", (t.MARGIN, sub_top, t.CONTENT_WIDTH, t.LINE_HEIGHT * 2))
    _put(_first(subtitle), layout.subtitle, p.run(t.TITLE_SIZE, colours.accent_light))
    _put(_new_paragraph(subtitle), layout.date_line, p.run(colour=colours.cover_text))


def _heading(slide: Slide, view: SlideView, p: _Palette) -> None:
    shapes, colours = slide.shapes, p.style.colours
    section = _box(shapes, "Section", (t.MARGIN, t.SECTION_TOP, t.CONTENT_WIDTH, t.LINE_HEIGHT))
    _put(_first(section), view.section.upper(), p.run(t.SECTION_SIZE, colours.accent, bold=True))
    title = _box(shapes, "Title", (t.MARGIN, t.TITLE_TOP, t.CONTENT_WIDTH, t.TITLE_HEIGHT))
    title.vertical_anchor = MSO_ANCHOR.BOTTOM
    _text(_first(title), view.title, p.run(t.TITLE_SIZE, colours.primary, title=True), p)
    rule = (t.MARGIN, t.RULE_TOP, t.CONTENT_WIDTH, t.RULE_HAIRLINE)
    _bar(shapes, "Rule", rule, colours.primary)


def _footer(slide: Slide, view: SlideView, p: _Palette) -> None:
    if view.footer is None:
        return
    width = Emu(t.CONTENT_WIDTH - t.ROW_HEIGHT * 2)
    footer = _box(slide.shapes, "Footer", (t.MARGIN, t.FOOTER_TOP, width, t.LINE_HEIGHT))
    _put(_first(footer), view.footer, p.small)
    box = (t.MARGIN + width, t.FOOTER_TOP, t.ROW_HEIGHT * 2, t.LINE_HEIGHT)
    page = _box(slide.shapes, "Page number", box)
    _first(page).alignment = PP_ALIGN.RIGHT
    _put(_first(page), str(view.page), p.small)


def _columns(count: int) -> tuple[Length, list[Length]]:
    """Width of each of ``count`` columns across the body, and their left edges."""
    width = Emu((t.CONTENT_WIDTH - t.GAP * (count - 1)) // count)
    return width, [Emu(t.MARGIN + i * (width + t.GAP)) for i in range(count)]


def _list(slide: Slide, layout: ListLayout, p: _Palette) -> None:
    width, lefts = _columns(len(layout.columns))
    height = Emu(t.BODY_BOTTOM - t.BODY_TOP)
    for number, (column, left) in enumerate(zip(layout.columns, lefts, strict=True)):
        frame = _box(slide.shapes, f"List {number}", (left, t.BODY_TOP, width, height))
        if column.heading:
            _put(_paragraph(frame), column.heading.upper(), p.label)
        for item in column.items:
            paragraph = _paragraph(frame)
            paragraph.space_before = t.SMALL_SIZE
            _put(paragraph, "\N{BULLET} ", p.bullet)
            _text(paragraph, item, p.body, p)


def _status(slide: Slide, layout: StatusLayout, p: _Palette) -> None:
    shapes, colours = slide.shapes, p.style.colours
    width, lefts = _columns(max(len(layout.cards), 1))
    for number, (card, left) in enumerate(zip(layout.cards, lefts, strict=False)):
        _bar(shapes, f"Card rule {number}", (left, t.BODY_TOP, width, t.RULE_THIN), colours.rule)
        top = Emu(t.BODY_TOP + t.GAP // 2)
        label = _box(shapes, f"Card {number}", (left, top, width, t.LINE_HEIGHT))
        _put(_first(label), card.label, p.strong)
        status_top = Emu(top + t.LINE_HEIGHT)
        _rag_dot(shapes, f"RAG {number}", (left, status_top), p.rag(card.rag))
        dot_room = t.LINE_HEIGHT
        status_box = (left + dot_room, status_top, width - dot_room, t.LINE_HEIGHT)
        status = _box(shapes, f"Card status {number}", status_box)
        _put(_first(status), card.rag.value, p.run(bold=True))
        reason_top = Emu(status_top + t.LINE_HEIGHT)
        reason = _box(shapes, f"Card reason {number}", (left, reason_top, width, t.ROW_HEIGHT * 2))
        _text(_first(reason), card.reason, p.run(t.TABLE_SIZE, colours.muted), p)
    messages_top = Emu(t.BODY_TOP + t.CARDS_HEIGHT)
    height = Emu(t.BODY_BOTTOM - messages_top)
    frame = _box(shapes, "Key messages", (t.MARGIN, messages_top, t.CONTENT_WIDTH, height))
    for number, message in enumerate(layout.messages, start=1):
        paragraph = _paragraph(frame)
        paragraph.space_before = t.SMALL_SIZE
        _put(paragraph, f"{number}   ", p.run(colour=colours.accent, title=True, bold=True))
        _text(paragraph, message, p.body, p)


def _cell(cell_frame: TextFrame, view: CellView, p: _Palette, *, header: bool = False) -> None:
    paragraph = cell_frame.paragraphs[0]
    if header:
        _put(
            paragraph, view.text.text.upper(), p.run(t.SMALL_SIZE, p.style.colours.muted, bold=True)
        )
        return
    if view.rag is not None:
        _put(paragraph, _DOT, p.run(t.TABLE_SIZE, p.rag(view.rag)))
    _text(paragraph, view.text, p.table, p)


def _without_table_style(frame: GraphicFrame) -> None:
    """Point the table at Office's no-style, no-grid table style (python-pptx has no API)."""
    for style_id in frame._element.iter(qn("a:tableStyleId")):
        style_id.text = _NO_STYLE_NO_GRID


def _table(slide: Slide, layout: TableLayout, p: _Palette) -> None:
    rows = len(layout.rows) + 1
    heights = [t.ROW_HEIGHT, *(t.row_height(count) for count in layout.row_lines)]
    height = Emu(sum(heights))
    frame = slide.shapes.add_table(
        rows, len(layout.headers), t.MARGIN, t.BODY_TOP, t.CONTENT_WIDTH, height
    )
    frame.name = "Table"
    table = frame.table
    table.horz_banding = False
    _without_table_style(frame)
    for index, row_height in enumerate(heights):
        table.rows[index].height = Emu(row_height)
    total = sum(layout.widths)
    for index, weight in enumerate(layout.widths):
        table.columns[index].width = Emu(t.CONTENT_WIDTH * weight // total)
    colours = p.style.colours
    header = tuple(CellView(TextView(text)) for text in layout.headers)
    for row_index, row in enumerate((header, *layout.rows)):
        for column, view in enumerate(row):
            cell = table.cell(row_index, column)
            _solid(cell.fill, colours.table_header if row_index == 0 else colours.background)
            _cell(cell.text_frame, view, p, header=row_index == 0)
    if layout.list_items:
        top = Emu(t.BODY_TOP + height + t.GAP)
        box = (t.MARGIN, top, t.CONTENT_WIDTH, t.BODY_BOTTOM - top)
        _list_under(slide, (layout.list_heading, layout.list_items), box, p)


def _list_under(
    slide: Slide, listing: tuple[str, Sequence[TextView]], box: Box, p: _Palette
) -> None:
    heading, items = listing
    frame = _box(slide.shapes, "List under table", box)
    _put(_paragraph(frame), heading.upper(), p.label)
    for item in items:
        paragraph = _paragraph(frame)
        _put(paragraph, "\N{BULLET} ", p.bullet)
        _text(paragraph, item, p.table, p)


def _options(slide: Slide, layout: OptionsLayout, p: _Palette) -> None:
    shapes, colours = slide.shapes, p.style.colours
    question = _box(shapes, "Question", (t.MARGIN, t.BODY_TOP, t.CONTENT_WIDTH, t.LINE_HEIGHT * 2))
    _text(_first(question), layout.question, p.strong, p)
    width, lefts = _columns(len(layout.options))
    top = Emu(t.BODY_TOP + t.ROW_HEIGHT * 2)
    for number, (option, left) in enumerate(zip(layout.options, lefts, strict=True)):
        rec = option.recommended
        colour, weight = (colours.accent, t.RULE_THICK) if rec else (colours.rule, t.RULE_THIN)
        _bar(shapes, f"Option rule {number}", (left, top, width, weight), colour)
        if rec:
            tag = _box(
                shapes, f"Option tag {number}", (left, top + t.GAP // 2, width, t.LINE_HEIGHT)
            )
            _put(_first(tag), _RECOMMENDED, p.run(t.SECTION_SIZE, colours.accent, bold=True))
        body_top = Emu(top + t.LINE_HEIGHT + t.GAP // 2)
        frame = _box(shapes, f"Option {number}", (left, body_top, width, t.OPTION_HEIGHT))
        _put(_first(frame), option.name, p.strong)
        for label, text in (
            ("Cost", option.cost),
            ("Timeline", option.timeline),
            ("Risk", option.risk),
        ):
            paragraph = _new_paragraph(frame)
            paragraph.space_before = t.SMALL_SIZE
            _put(paragraph, f"{label}: ", p.run(t.TABLE_SIZE, colours.muted, bold=True))
            _text(paragraph, text, p.table, p)
    ask_top = Emu(t.BODY_BOTTOM - t.ROW_HEIGHT * 2)
    _bar(shapes, "Ask rule", (t.MARGIN, ask_top, t.RULE_THICK, t.ROW_HEIGHT * 2), colours.accent)
    ask = _box(
        shapes, "Ask", (t.MARGIN + t.GAP, ask_top, t.CONTENT_WIDTH - t.GAP, t.ROW_HEIGHT * 2)
    )
    _put(_first(ask), f"{layout.deadline}. ", p.run(t.TABLE_SIZE, colours.primary, bold=True))
    _text(_first(ask), layout.cost_of_delay, p.table, p)
    _text(_new_paragraph(ask), layout.approval, p.strong, p)


def _body(slide: Slide, view: SlideView, p: _Palette) -> None:
    layout = view.layout
    if isinstance(layout, CoverLayout):
        _cover(slide, layout, p)
        return
    _solid(slide.background.fill, p.style.colours.background)
    _heading(slide, view, p)
    if isinstance(layout, ListLayout):
        _list(slide, layout, p)
    elif isinstance(layout, StatusLayout):
        _status(slide, layout, p)
    elif isinstance(layout, TableLayout):
        _table(slide, layout, p)
    elif isinstance(layout, OptionsLayout):
        _options(slide, layout, p)
    else:
        assert isinstance(layout, EmptyLayout)  # noqa: S101 - exhaustive over Layout


class PptxPackRenderer:
    """Draws the SteerCo Pack as a .pptx file in a style (PackArtifactPort)."""

    def __init__(self, style: PackStyle | None = None) -> None:
        """Use ``style``, or the approved default style when none is given."""
        self._palette = _Palette(style or PackStyle())

    def render_pack(self, view: PackView) -> bytes:
        """Return the .pptx file of ``view``, one slide per view slide, in order."""
        deck = Presentation()
        deck.slide_width = t.SLIDE_WIDTH
        deck.slide_height = t.SLIDE_HEIGHT
        blank = deck.slide_layouts[_BLANK_LAYOUT]
        for slide_view in view.slides:
            slide = deck.slides.add_slide(blank)
            _body(slide, slide_view, self._palette)
            _footer(slide, slide_view, self._palette)
        out = io.BytesIO()
        deck.save(out)
        return out.getvalue()
