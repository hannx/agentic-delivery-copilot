"""PackArtifactPort over python-pptx 1.0.x: the SteerCo Pack as a .pptx on the fictional template.

The renderer only places and styles what the deck view gives it (G-8): it computes no value,
decides no order and writes no text of its own beyond the style's brand wordmark. Brand,
fonts and colours come from a :class:`SteercoStyle` (the approved default when none is given);
every shape is drawn flat, with no theme style, shadow or gradient. Slides are
laid out on the 12-column grid by their layout; runs, tables and boxes are styled in
:mod:`delivery_copilot.adapters.steerco_pptx_blocks`. The package is re-zipped with fixed
entry times, so the same deck gives the same bytes.
"""

from __future__ import annotations

import zipfile
from io import BytesIO
from typing import Final

from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.shapes.autoshape import Shape
from pptx.shapes.base import BaseShape
from pptx.slide import Slide
from pptx.text.text import _Paragraph
from pptx.util import Emu, Inches, Length

from delivery_contracts.steerco_style import SteercoStyle
from delivery_copilot.adapters.steerco_pptx_blocks import (
    NO_INSET,
    Place,
    add_run,
    draw_box,
    draw_table,
    highlight,
    set_font,
    solid,
    text_box,
    write_paragraphs,
)
from delivery_copilot.adapters.steerco_template import (
    BODY_HEIGHT,
    BODY_SIZE,
    BODY_TOP,
    CONTENT_WIDTH,
    COVER_BAR_WIDTH,
    COVER_LINE_SIZE,
    COVER_TITLE_SIZE,
    DIVIDER_TITLE_SIZE,
    FOOTER_HEIGHT,
    FOOTER_TOP,
    GUTTER,
    MARGIN_X,
    PAGE_NUMBER_WIDTH,
    RULE_WIDTH,
    RULE_Y,
    SLIDE_HEIGHT,
    SMALL_SIZE,
    TABLE_SIZE,
    TITLE_HEIGHT,
    TITLE_LAYOUT,
    TITLE_SIZE,
    TITLE_TOP,
    WORDMARK_SIZE,
    WORDMARK_SPACING,
    column_span,
    new_presentation,
    rgb,
)
from delivery_copilot.domain.steerco_deck_view import (
    Layout,
    RunKind,
    SlideView,
    SteercoDeck,
    TextRun,
)

TITLE_NAME: Final = "Title"
FOOTER_SOURCE_NAME: Final = "Footer source"
FOOTER_PAGE_NAME: Final = "Footer page"
ZIP_TIME: Final = (1980, 1, 1, 0, 0, 0)
"""Every package entry's time: the earliest a zip can hold, so no wall-clock time enters."""
LEAD_HEIGHT: Final = Inches(0.6)
"""Height of the lead paragraph above a table (the question on a decision detail slide)."""
COVER_LEFT: Final = Inches(0.75)
COVER_TEXT_WIDTH: Final = Inches(11)
WORDMARK_TOP: Final = Inches(0.5)
COVER_TITLE_TOP: Final = Inches(1.6)
COVER_TITLE_HEIGHT: Final = Inches(1.2)
COVER_LINE_TOP: Final = Inches(2.9)
LINE_HEIGHT: Final = Inches(0.5)
TAG_TOP: Final = Inches(3.6)
TAG_WIDTH: Final = Inches(2.6)
TAG_HEIGHT: Final = Inches(0.4)
DIVIDER_TOP: Final = Inches(3.1)
FULL: Final = (0, 12)
MAIN: Final = (0, 8)
SIDE: Final = (8, 4)
LEFT_HALF: Final = (0, 6)
RIGHT_HALF: Final = (6, 6)


# --- slide furniture ---


def _background(slide: Slide, colour: str) -> None:
    solid(slide.background.fill, colour)


def _flat(shape: BaseShape) -> None:
    """Drop the theme style python-pptx gives every shape and connector.

    PowerPoint and LibreOffice draw that ``p:style`` as a shadow or gradient from the theme;
    without it the shape is drawn exactly as set here.
    """
    element = shape._element  # python-pptx has no API to drop the theme style
    theme_style = element.find(qn("p:style"))
    if theme_style is not None:
        element.remove(theme_style)


def _title(slide: Slide, view: SlideView, place: Place, style: SteercoStyle) -> None:
    title = slide.shapes.title
    if title is None:  # pragma: no cover - the title layout always has a title placeholder
        msg = "the title layout has no title placeholder"
        raise LookupError(msg)
    title.name = TITLE_NAME
    title.left, title.top, title.width, title.height = place
    frame = title.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = NO_INSET
    paragraph = frame.paragraphs[0]
    paragraph.alignment = PP_ALIGN.LEFT
    size, colour = TITLE_SIZE, style.colours.title
    if view.layout is Layout.COVER:
        size = COVER_TITLE_SIZE
    elif view.layout is Layout.DIVIDER:
        size, colour = DIVIDER_TITLE_SIZE, style.colours.on_primary
    for run in view.title:
        added = paragraph.add_run()
        added.text = run.text
        set_font(added, size, colour, style.fonts.title, bold=True)
        if run.kind is RunKind.PLACEHOLDER:
            highlight(added, style.colours.tint)


def _rule(slide: Slide, style: SteercoStyle) -> None:
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, MARGIN_X, RULE_Y, Emu(MARGIN_X + CONTENT_WIDTH), RULE_Y
    )
    line.name = "Title rule"
    _flat(line)
    line.line.color.rgb = rgb(style.colours.rule)
    line.line.width = RULE_WIDTH


def _footer(slide: Slide, view: SlideView, style: SteercoStyle) -> None:
    if view.footer is None:
        return
    source_width = Emu(CONTENT_WIDTH - PAGE_NUMBER_WIDTH)
    left = text_box(slide, (MARGIN_X, FOOTER_TOP, source_width, FOOTER_HEIGHT), FOOTER_SOURCE_NAME)
    _font_run(left.paragraphs[0], view.footer.source, style)
    right = text_box(
        slide,
        (Emu(MARGIN_X + source_width), FOOTER_TOP, PAGE_NUMBER_WIDTH, FOOTER_HEIGHT),
        FOOTER_PAGE_NAME,
    )
    right.paragraphs[0].alignment = PP_ALIGN.RIGHT
    _font_run(right.paragraphs[0], view.footer.page, style)


def _font_run(paragraph: _Paragraph, text: str, style: SteercoStyle) -> None:
    run = paragraph.add_run()
    run.text = text
    set_font(run, SMALL_SIZE, style.colours.muted, style.fonts.body)


def _filled_shape(slide: Slide, place: Place, colour: str, name: str) -> Shape:
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *place)
    shape.name = name
    _flat(shape)
    solid(shape.fill, colour)
    shape.line.fill.background()
    return shape


# --- layouts ---


def _place(span: tuple[int, int], top: Length, height: Length) -> Place:
    left, width = column_span(*span)
    return left, top, width, height


def _body(slide: Slide, view: SlideView, place: Place, style: SteercoStyle) -> None:
    frame = text_box(slide, place, "Body")
    write_paragraphs(frame, view.body, BODY_SIZE, style)


TABLE_SPANS: Final = {
    Layout.TABLE: (FULL, None),
    Layout.TABLE_AND_BOX: (MAIN, SIDE),
    Layout.TABLE_AND_BOX_HALVES: (LEFT_HALF, RIGHT_HALF),
}
"""Where the table and the box go on a table layout."""


def _table_layout(slide: Slide, view: SlideView, style: SteercoStyle) -> None:
    top: Length = BODY_TOP
    height: Length = BODY_HEIGHT
    if view.body:
        _body(slide, view, _place(FULL, top, LEAD_HEIGHT), style)
        top, height = Emu(top + LEAD_HEIGHT + GUTTER), Emu(height - LEAD_HEIGHT - GUTTER)
    table_span, box_span = TABLE_SPANS[view.layout]
    if view.table is not None:
        left, _, width, _ = _place(table_span, top, height)
        draw_table(slide, view.table, (left, top, width), style)
    if view.box is not None and box_span is not None:
        draw_box(slide, view.box, _place(box_span, top, height), style)


def _content(slide: Slide, view: SlideView, style: SteercoStyle) -> None:
    _background(slide, style.colours.background)
    _title(slide, view, (MARGIN_X, TITLE_TOP, CONTENT_WIDTH, TITLE_HEIGHT), style)
    _rule(slide, style)
    if view.layout in TABLE_SPANS:
        _table_layout(slide, view, style)
    elif view.layout is Layout.TEXT:
        _body(slide, view, _place(FULL, BODY_TOP, BODY_HEIGHT), style)
    elif view.layout is Layout.TEXT_AND_BOX:
        _body(slide, view, _place(MAIN, BODY_TOP, BODY_HEIGHT), style)
        if view.box is not None:
            draw_box(slide, view.box, _place(SIDE, BODY_TOP, BODY_HEIGHT), style)
    elif view.layout is Layout.TEXT_AND_TABLE:
        _body(slide, view, _place(MAIN, BODY_TOP, BODY_HEIGHT), style)
        if view.table is not None:
            left, _, width, _ = _place(SIDE, BODY_TOP, BODY_HEIGHT)
            draw_table(slide, view.table, (left, BODY_TOP, width), style)
    _footer(slide, view, style)


def _wordmark(slide: Slide, style: SteercoStyle) -> None:
    if not style.brand:
        return
    mark = text_box(slide, (COVER_LEFT, WORDMARK_TOP, COVER_TEXT_WIDTH, LINE_HEIGHT), "Wordmark")
    run = mark.paragraphs[0].add_run()
    run.text = style.brand.upper()
    set_font(run, WORDMARK_SIZE, style.colours.primary, style.fonts.body, bold=True)
    run._r.get_or_add_rPr().set("spc", str(WORDMARK_SPACING))  # letter spacing


def _cover(slide: Slide, view: SlideView, style: SteercoStyle) -> None:
    colours = style.colours
    _background(slide, colours.background)
    bar = (Emu(0), Emu(0), COVER_BAR_WIDTH, SLIDE_HEIGHT)
    _filled_shape(slide, bar, colours.primary, "Cover bar")
    _wordmark(slide, style)
    title = (COVER_LEFT, COVER_TITLE_TOP, COVER_TEXT_WIDTH, COVER_TITLE_HEIGHT)
    _title(slide, view, title, style)
    line = text_box(
        slide, (COVER_LEFT, COVER_LINE_TOP, COVER_TEXT_WIDTH, LINE_HEIGHT), "Cover line"
    )
    write_paragraphs(line, view.body, COVER_LINE_SIZE, style)
    if view.tag is not None:
        place = (COVER_LEFT, TAG_TOP, TAG_WIDTH, TAG_HEIGHT)
        tag = _filled_shape(slide, place, colours.tint, "Review tag")
        label = TextRun(RunKind.TEXT, view.tag)
        add_run(tag.text_frame.paragraphs[0], label, TABLE_SIZE, style, bold=True)


def _divider(slide: Slide, view: SlideView, style: SteercoStyle) -> None:
    _background(slide, style.colours.primary)
    _title(slide, view, (MARGIN_X, DIVIDER_TOP, CONTENT_WIDTH, TITLE_HEIGHT), style)


def _deterministic(package: bytes) -> bytes:
    """The package re-zipped in the same entry order with every entry time fixed."""
    output = BytesIO()
    with (
        zipfile.ZipFile(BytesIO(package)) as source,
        zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as target,
    ):
        for entry in source.infolist():
            info = zipfile.ZipInfo(entry.filename, date_time=ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            target.writestr(info, source.read(entry.filename))
    return output.getvalue()


class PptxSteercoRenderer:
    """Renders the SteerCo Pack's deck view on the template, in a style, with python-pptx."""

    def __init__(self, style: SteercoStyle | None = None) -> None:
        """Use ``style``, or the approved default style when none is given."""
        self._style = style or SteercoStyle()

    def render_steerco_pack(self, deck: SteercoDeck) -> bytes:
        """Return the .pptx file of ``deck``; the same deck and style give the same bytes."""
        style = self._style
        prs = new_presentation(deck.title, style)
        layout = prs.slide_layouts[TITLE_LAYOUT]
        for view in deck.slides:
            slide = prs.slides.add_slide(layout)
            if view.layout is Layout.COVER:
                _cover(slide, view, style)
            elif view.layout is Layout.DIVIDER:
                _divider(slide, view, style)
            else:
                _content(slide, view, style)
        buffer = BytesIO()
        prs.save(buffer)
        return _deterministic(buffer.getvalue())
