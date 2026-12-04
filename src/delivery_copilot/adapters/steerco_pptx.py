"""PackArtifactPort over python-pptx 1.0.x: the SteerCo Pack as a .pptx on the fictional template.

The renderer only places and styles what the deck view gives it (G-8): it computes no value,
decides no order and writes no text of its own beyond the template's wordmark. Slides are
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
from pptx.shapes.autoshape import Shape
from pptx.slide import Slide
from pptx.text.text import _Paragraph
from pptx.util import Emu, Inches, Length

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
    INK,
    LILAC,
    MARGIN_X,
    MIST,
    PAGE_NUMBER_WIDTH,
    PLUM,
    RULE_WIDTH,
    RULE_Y,
    SLATE,
    SLIDE_HEIGHT,
    SMALL_SIZE,
    TABLE_SIZE,
    TITLE_HEIGHT,
    TITLE_LAYOUT,
    TITLE_SIZE,
    TITLE_TOP,
    WHITE,
    WORDMARK,
    WORDMARK_SIZE,
    WORDMARK_SPACING,
    brand_notes_master,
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


def _title(slide: Slide, view: SlideView, place: Place) -> None:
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
    size, colour = TITLE_SIZE, INK
    if view.layout is Layout.COVER:
        size = COVER_TITLE_SIZE
    elif view.layout is Layout.DIVIDER:
        size, colour = DIVIDER_TITLE_SIZE, WHITE
    for run in view.title:
        added = paragraph.add_run()
        added.text = run.text
        set_font(added, size, colour, bold=True)
        if run.kind is RunKind.PLACEHOLDER:
            highlight(added)


def _rule(slide: Slide) -> None:
    line = slide.shapes.add_connector(
        MSO_CONNECTOR.STRAIGHT, MARGIN_X, RULE_Y, Emu(MARGIN_X + CONTENT_WIDTH), RULE_Y
    )
    line.name = "Title rule"
    line.line.color.rgb = rgb(MIST)
    line.line.width = RULE_WIDTH


def _footer(slide: Slide, view: SlideView) -> None:
    if view.footer is None:
        return
    source_width = Emu(CONTENT_WIDTH - PAGE_NUMBER_WIDTH)
    left = text_box(slide, (MARGIN_X, FOOTER_TOP, source_width, FOOTER_HEIGHT), FOOTER_SOURCE_NAME)
    _font_run(left.paragraphs[0], view.footer.source)
    right = text_box(
        slide,
        (Emu(MARGIN_X + source_width), FOOTER_TOP, PAGE_NUMBER_WIDTH, FOOTER_HEIGHT),
        FOOTER_PAGE_NAME,
    )
    right.paragraphs[0].alignment = PP_ALIGN.RIGHT
    _font_run(right.paragraphs[0], view.footer.page)


def _font_run(paragraph: _Paragraph, text: str) -> None:
    run = paragraph.add_run()
    run.text = text
    set_font(run, SMALL_SIZE, SLATE)


def _filled_shape(slide: Slide, place: Place, colour: str, name: str) -> Shape:
    shape = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, *place)
    shape.name = name
    solid(shape.fill, colour)
    shape.line.fill.background()
    return shape


# --- layouts ---


def _place(span: tuple[int, int], top: Length, height: Length) -> Place:
    left, width = column_span(*span)
    return left, top, width, height


def _body(
    slide: Slide, view: SlideView, span: tuple[int, int], top: Length, height: Length
) -> None:
    frame = text_box(slide, _place(span, top, height), "Body")
    write_paragraphs(frame, view.body, BODY_SIZE)


TABLE_SPANS: Final = {
    Layout.TABLE: (FULL, None),
    Layout.TABLE_AND_BOX: (MAIN, SIDE),
    Layout.TABLE_AND_BOX_HALVES: (LEFT_HALF, RIGHT_HALF),
}
"""Where the table and the box go on a table layout."""


def _table_layout(slide: Slide, view: SlideView) -> None:
    top: Length = BODY_TOP
    height: Length = BODY_HEIGHT
    if view.body:
        _body(slide, view, FULL, top, LEAD_HEIGHT)
        top, height = Emu(top + LEAD_HEIGHT + GUTTER), Emu(height - LEAD_HEIGHT - GUTTER)
    table_span, box_span = TABLE_SPANS[view.layout]
    if view.table is not None:
        left, _, width, _ = _place(table_span, top, height)
        draw_table(slide, view.table, left, top, width)
    if view.box is not None and box_span is not None:
        draw_box(slide, view.box, _place(box_span, top, height))


def _content(slide: Slide, view: SlideView) -> None:
    _background(slide, WHITE)
    _title(slide, view, (MARGIN_X, TITLE_TOP, CONTENT_WIDTH, TITLE_HEIGHT))
    _rule(slide)
    if view.layout in TABLE_SPANS:
        _table_layout(slide, view)
    elif view.layout is Layout.TEXT:
        _body(slide, view, FULL, BODY_TOP, BODY_HEIGHT)
    elif view.layout is Layout.TEXT_AND_BOX:
        _body(slide, view, MAIN, BODY_TOP, BODY_HEIGHT)
        if view.box is not None:
            draw_box(slide, view.box, _place(SIDE, BODY_TOP, BODY_HEIGHT))
    elif view.layout is Layout.TEXT_AND_TABLE:
        _body(slide, view, MAIN, BODY_TOP, BODY_HEIGHT)
        if view.table is not None:
            left, _, width, _ = _place(SIDE, BODY_TOP, BODY_HEIGHT)
            draw_table(slide, view.table, left, BODY_TOP, width)
    _footer(slide, view)


def _cover(slide: Slide, view: SlideView) -> None:
    _background(slide, WHITE)
    _filled_shape(slide, (Emu(0), Emu(0), COVER_BAR_WIDTH, SLIDE_HEIGHT), PLUM, "Cover bar")
    mark = text_box(slide, (COVER_LEFT, WORDMARK_TOP, COVER_TEXT_WIDTH, LINE_HEIGHT), "Wordmark")
    run = mark.paragraphs[0].add_run()
    run.text = WORDMARK
    set_font(run, WORDMARK_SIZE, PLUM, bold=True)
    run._r.get_or_add_rPr().set("spc", str(WORDMARK_SPACING))  # letter spacing
    _title(slide, view, (COVER_LEFT, COVER_TITLE_TOP, COVER_TEXT_WIDTH, COVER_TITLE_HEIGHT))
    line = text_box(
        slide, (COVER_LEFT, COVER_LINE_TOP, COVER_TEXT_WIDTH, LINE_HEIGHT), "Cover line"
    )
    write_paragraphs(line, view.body, COVER_LINE_SIZE)
    if view.tag is not None:
        tag = _filled_shape(
            slide, (COVER_LEFT, TAG_TOP, TAG_WIDTH, TAG_HEIGHT), LILAC, "Review tag"
        )
        add_run(
            tag.text_frame.paragraphs[0], TextRun(RunKind.TEXT, view.tag), TABLE_SIZE, bold=True
        )


def _divider(slide: Slide, view: SlideView) -> None:
    _background(slide, PLUM)
    _title(slide, view, (MARGIN_X, DIVIDER_TOP, CONTENT_WIDTH, TITLE_HEIGHT))


def _notes(slide: Slide, view: SlideView) -> None:
    """Write the speaker notes, one paragraph each; a slide without notes gets no notes page."""
    frame = slide.notes_slide.notes_text_frame if view.notes else None
    if frame is not None:
        frame.text = "\n".join(view.notes)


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
    """Renders the SteerCo Pack's deck view on the fictional template with python-pptx."""

    def render_steerco_pack(self, deck: SteercoDeck) -> bytes:
        """Return the .pptx file of ``deck``; the same deck gives the same bytes."""
        prs = new_presentation(deck.title)
        layout = prs.slide_layouts[TITLE_LAYOUT]
        for view in deck.slides:
            slide = prs.slides.add_slide(layout)
            if view.layout is Layout.COVER:
                _cover(slide, view)
            elif view.layout is Layout.DIVIDER:
                _divider(slide, view)
            else:
                _content(slide, view)
            _notes(slide, view)
        if any(view.notes for view in deck.slides):
            brand_notes_master(prs)
        buffer = BytesIO()
        prs.save(buffer)
        return _deterministic(buffer.getvalue())
