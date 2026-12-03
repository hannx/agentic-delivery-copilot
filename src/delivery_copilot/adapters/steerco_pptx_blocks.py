"""Drawing blocks of the SteerCo Pack: styled runs, paragraphs, text boxes, tables and boxes.

Colours and fonts come from the deck's :class:`SteercoStyle`; each run kind has one look
(visual standard sections 3 and 8): text in the text colour at the block's size; Citations
and review notes 9 pt in the muted colour; placeholders highlighted in the tint
(``a:highlight`` is put before ``a:latin`` to keep the schema order); ``[Unverified]`` in the
warning colour. A status chip is a table cell filled with its RAG colour, the word in bold
text colour and any review note small in the text colour. Tables have a primary header row,
tinted alternate rows and rule-coloured lines, and no built-in table style.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from pptx.dml.fill import FillFormat
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.shapes.autoshape import Shape
from pptx.shapes.graphfrm import GraphicFrame
from pptx.slide import Slide
from pptx.table import _Cell
from pptx.text.text import TextFrame, _Paragraph, _Run
from pptx.util import Emu, Inches, Length, Pt

from delivery_contracts.answer_key import RagStatus
from delivery_contracts.steerco_style import SteercoStyle
from delivery_copilot.adapters.steerco_template import (
    BODY_SIZE,
    CHIP_SIZE,
    RULE_WIDTH,
    SMALL_SIZE,
    TABLE_SIZE,
    rgb,
)
from delivery_copilot.domain.steerco_deck_view import (
    Box,
    Cell,
    Paragraph,
    RagChip,
    RunKind,
    TableBlock,
    TextRun,
)

type Place = tuple[Length, Length, Length, Length]
"""Left, top, width and height of a shape."""

NO_STYLE_NO_GRID: Final = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
"""Office's built-in table style with no fills or lines, so only the deck's style shows."""
SMALL_KINDS: Final = frozenset({RunKind.CITATION, RunKind.REVIEW_NOTE})
ROW_HEIGHT: Final = Inches(0.4)
PARAGRAPH_GAP: Final = Pt(6)
BULLET: Final = "\N{BULLET}"
BULLET_INDENT: Final = Inches(0.25)
BOX_INSET: Final = Inches(0.1)
NO_INSET: Final = Emu(0)


# --- runs and paragraphs ---


def chip_fill(style: SteercoStyle, status: RagStatus) -> str:
    """The style's fill of a RAG Status chip."""
    rag = style.rag
    return {RagStatus.RED: rag.red, RagStatus.AMBER: rag.amber, RagStatus.GREEN: rag.green}[status]


def set_font(run: _Run, size: Length, colour: str, font_name: str, *, bold: bool = False) -> None:
    """Style ``run``: ``font_name`` at ``size`` in ``colour``, bold or not."""
    font = run.font
    font.size = size
    font.bold = bold
    font.color.rgb = rgb(colour)
    font.name = font_name


def highlight(run: _Run, tint: str) -> None:
    """Highlight ``run`` in ``tint``; ``a:highlight`` goes before ``a:latin`` (schema order)."""
    properties = run._r.get_or_add_rPr()  # python-pptx has no highlight API
    mark = OxmlElement("a:highlight")
    colour = OxmlElement("a:srgbClr")
    colour.set("val", tint)
    mark.append(colour)
    properties.find(qn("a:latin")).addprevious(mark)


def add_run(
    paragraph: _Paragraph,
    run: TextRun,
    size: Length,
    style: SteercoStyle,
    *,
    bold: bool = False,
) -> None:
    """Add ``run`` to ``paragraph`` styled by its kind; text runs at ``size``."""
    added = paragraph.add_run()
    added.text = run.text
    colours, font = style.colours, style.fonts.body
    if run.kind in SMALL_KINDS:
        set_font(added, SMALL_SIZE, colours.muted, font)
    elif run.kind is RunKind.UNVERIFIED:
        set_font(added, size, colours.warning, font, bold=bold)
    else:
        set_font(added, size, colours.text, font, bold=bold)
    if run.kind is RunKind.PLACEHOLDER:
        highlight(added, colours.tint)


def add_runs(
    paragraph: _Paragraph,
    runs: Sequence[TextRun],
    size: Length,
    style: SteercoStyle,
    *,
    bold: bool = False,
) -> None:
    """Add each of ``runs`` to ``paragraph`` styled by its kind."""
    for run in runs:
        add_run(paragraph, run, size, style, bold=bold)


def _bullet(paragraph: _Paragraph, font_name: str) -> None:
    properties = paragraph._p.get_or_add_pPr()  # python-pptx has no bullet API
    properties.set("marL", str(BULLET_INDENT))
    properties.set("indent", str(-BULLET_INDENT))
    font = OxmlElement("a:buFont")
    font.set("typeface", font_name)
    char = OxmlElement("a:buChar")
    char.set("char", BULLET)
    properties.append(font)
    properties.append(char)


def _new_paragraph(frame: TextFrame) -> _Paragraph:
    paragraph: _Paragraph = frame.add_paragraph()  # type: ignore[no-untyped-call]  # python-pptx leaves it unannotated
    return paragraph


def write_paragraphs(
    frame: TextFrame, paragraphs: Sequence[Paragraph], size: Length, style: SteercoStyle
) -> None:
    """Write ``paragraphs`` into ``frame``, bullets and all, at ``size``."""
    for index, paragraph in enumerate(paragraphs):
        target = frame.paragraphs[0] if index == 0 else _new_paragraph(frame)
        target.space_after = PARAGRAPH_GAP
        if paragraph.bullet:
            _bullet(target, style.fonts.body)
        add_runs(target, paragraph.runs, size, style)


def text_shape(slide: Slide, box: Place, name: str, inset: Length = NO_INSET) -> Shape:
    """Add a word-wrapped text box named ``name`` at ``box`` with equal insets."""
    shape = slide.shapes.add_textbox(*box)
    shape.name = name
    frame: TextFrame = shape.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = inset
    frame.margin_top = frame.margin_bottom = inset
    return shape


def text_box(slide: Slide, box: Place, name: str) -> TextFrame:
    """Add a word-wrapped text box with no insets and return its text frame."""
    frame: TextFrame = text_shape(slide, box, name).text_frame
    return frame


def solid(fill: FillFormat, colour: str) -> None:
    """Fill ``fill`` with one solid colour."""
    fill.solid()  # type: ignore[no-untyped-call]  # python-pptx leaves it unannotated
    fill.fore_color.rgb = rgb(colour)


# --- tables and boxes ---


def _border(cell: _Cell, rule: str) -> None:
    """Lines in ``rule`` on all four sides; line elements come before the fill (schema order)."""
    properties = cell._tc.get_or_add_tcPr()  # python-pptx has no border API
    for side in ("a:lnB", "a:lnT", "a:lnR", "a:lnL"):
        line = OxmlElement(side)
        line.set("w", str(RULE_WIDTH))
        fill = OxmlElement("a:solidFill")
        colour = OxmlElement("a:srgbClr")
        colour.set("val", rule)
        fill.append(colour)
        line.append(fill)
        properties.insert(0, line)


def _fill(cell: _Cell, colour: str, style: SteercoStyle) -> None:
    solid(cell.fill, colour)
    _border(cell, style.colours.rule)


def _chip_notes(paragraph: _Paragraph, notes: Sequence[TextRun], style: SteercoStyle) -> None:
    """Review notes on a chip: small, in the text colour, the one colour checked on each fill."""
    for note in notes:
        added = paragraph.add_run()
        added.text = note.text
        set_font(added, SMALL_SIZE, style.colours.text, style.fonts.body)


def _cell(cell: _Cell, content: Cell, row_colour: str, style: SteercoStyle) -> None:
    paragraph = cell.text_frame.paragraphs[0]
    if isinstance(content, RagChip):
        status = content.status
        fill = style.colours.background if status is None else chip_fill(style, status)
        _fill(cell, fill, style)
        label = TextRun(RunKind.TEXT, content.label)
        add_run(paragraph, label, CHIP_SIZE, style, bold=True)
        _chip_notes(paragraph, content.notes, style)
        return
    _fill(cell, row_colour, style)
    add_runs(paragraph, content.runs, TABLE_SIZE, style)


def _widths(weights: Sequence[int], width: Length) -> list[Emu]:
    total = sum(weights)
    widths = [Emu(width * weight // total) for weight in weights]
    widths[-1] = Emu(width - sum(widths[:-1]))
    return widths


def _without_table_style(frame: GraphicFrame) -> None:
    """Point the table at the no-style, no-grid table style (python-pptx has no API for it)."""
    for style_id in frame._element.iter(qn("a:tableStyleId")):
        style_id.text = NO_STYLE_NO_GRID


def draw_table(
    slide: Slide,
    block: TableBlock,
    place: tuple[Length, Length, Length],
    style: SteercoStyle,
) -> None:
    """Draw ``block`` at ``place`` (left, top, width) in the style's table colours.

    The header row is filled with the primary colour, alternate rows with the tint, and every
    cell has lines in the rule colour.
    """
    left, top, width = place
    rows = 1 + len(block.rows)
    frame = slide.shapes.add_table(
        rows, len(block.header), left, top, width, Emu(ROW_HEIGHT * rows)
    )
    frame.name = "Table"
    _without_table_style(frame)
    table = frame.table
    colours = style.colours
    table.first_row = True
    table.horz_banding = False
    for index, column_width in enumerate(_widths(block.weights, width)):
        table.columns[index].width = column_width
    for index, heading in enumerate(block.header):
        cell = table.cell(0, index)
        _fill(cell, colours.primary, style)
        added = cell.text_frame.paragraphs[0].add_run()
        added.text = heading
        set_font(added, TABLE_SIZE, colours.on_primary, style.fonts.body, bold=True)
    for row_index, row in enumerate(block.rows, start=1):
        colour = colours.tint if row_index % 2 == 0 else colours.background
        for column_index, content in enumerate(row):
            _cell(table.cell(row_index, column_index), content, colour, style)


def draw_box(slide: Slide, box: Box, place: Place, style: SteercoStyle) -> None:
    """Draw ``box``: a rule-bordered text box with its bold heading, then its paragraphs."""
    shape = text_shape(slide, place, "Box", BOX_INSET)
    frame: TextFrame = shape.text_frame
    shape.line.color.rgb = rgb(style.colours.rule)
    shape.line.width = RULE_WIDTH
    heading = frame.paragraphs[0]
    heading.space_after = PARAGRAPH_GAP
    add_run(heading, TextRun(RunKind.TEXT, box.heading), BODY_SIZE, style, bold=True)
    for paragraph in box.paragraphs:
        target = _new_paragraph(frame)
        target.space_after = PARAGRAPH_GAP
        if paragraph.bullet:
            _bullet(target, style.fonts.body)
        add_runs(target, paragraph.runs, BODY_SIZE, style)
