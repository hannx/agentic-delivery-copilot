"""Drawing blocks of the SteerCo Pack: styled runs, paragraphs, text boxes, tables and boxes.

Each run kind has one style (visual standard sections 3 and 8): text in navy at the block's
size; Citations and review notes 12 pt slate; placeholders navy with a dotted blue underline
(``a:uFill`` is put before ``a:latin`` to keep the schema order), never a fill;
``[Unverified]`` in rust. Every run is Arial; bullets are blue. A status is a dot in its
Okabe-Ito colour beside its words in navy. Tables have no fills and no vertical lines: a
slate header row in capitals, a navy line under it, grey lines between rows, and number
columns right-aligned.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from pptx.dml.fill import FillFormat
from pptx.enum.text import PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import BaseOxmlElement, OxmlElement
from pptx.shapes.autoshape import Shape
from pptx.slide import Slide
from pptx.table import _Cell
from pptx.text.text import TextFrame, _Paragraph, _Run
from pptx.util import Emu, Inches, Length, Pt

from delivery_copilot.adapters.steerco_template import (
    ACCENT,
    BODY_SIZE,
    FONT,
    HEADER_RULE_WIDTH,
    NAVY,
    RULE_GREY,
    RULE_WIDTH,
    RUST,
    SLATE,
    SMALL_SIZE,
    STATUS_COLOURS,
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

STATUS_DOT: Final = "\N{BLACK CIRCLE} "
"""The marker before a status's words, in the status's colour."""
NO_STYLE_TABLE: Final = "{2D5ABB26-0587-4C30-8999-92F81FD0307C}"
"""The built-in "No Style, No Grid" table style, so no default fill or line shows through."""
SMALL_KINDS: Final = frozenset({RunKind.CITATION, RunKind.REVIEW_NOTE})
ROW_HEIGHT: Final = Inches(0.4)
PARAGRAPH_GAP: Final = Pt(6)
BULLET: Final = "\N{BULLET}"
BULLET_INDENT: Final = Inches(0.25)
BOX_INSET: Final = Inches(0.1)
NO_INSET: Final = Emu(0)


# --- runs and paragraphs ---


def set_font(
    run: _Run, size: Length, colour: str, *, bold: bool = False, typeface: str = FONT
) -> None:
    """Style ``run``: ``typeface`` (Arial unless given) at ``size`` in ``colour``, bold or not."""
    font = run.font
    font.size = size
    font.bold = bold
    font.color.rgb = rgb(colour)
    font.name = typeface


def _srgb(colour: str) -> BaseOxmlElement:
    value = OxmlElement("a:srgbClr")
    value.set("val", colour)
    return value


def solid_fill(colour: str) -> BaseOxmlElement:
    """An ``a:solidFill`` element of one colour."""
    fill = OxmlElement("a:solidFill")
    fill.append(_srgb(colour))
    return fill


def capitals(run: _Run, spacing: int | None = None) -> None:
    """Draw ``run`` in capitals (its text stays as written), letter-spaced if ``spacing``."""
    properties = run._r.get_or_add_rPr()  # python-pptx has no capitals API
    properties.set("cap", "all")
    if spacing is not None:
        properties.set("spc", str(spacing))


def mark_placeholder(run: _Run) -> None:
    """Underline ``run`` dotted in blue; ``a:uFill`` goes before ``a:latin`` (schema order)."""
    properties = run._r.get_or_add_rPr()  # python-pptx has no underline-colour API
    properties.set("u", "dotted")
    underline = OxmlElement("a:uFill")
    underline.append(solid_fill(ACCENT))
    properties.find(qn("a:latin")).addprevious(underline)


def add_run(
    paragraph: _Paragraph,
    run: TextRun,
    size: Length,
    *,
    bold: bool = False,
    colour: str = NAVY,
) -> None:
    """Add ``run`` to ``paragraph`` styled by its kind; text runs at ``size`` in ``colour``."""
    added = paragraph.add_run()
    added.text = run.text
    if run.kind in SMALL_KINDS:
        set_font(added, SMALL_SIZE, SLATE)
    elif run.kind is RunKind.UNVERIFIED:
        set_font(added, size, RUST, bold=bold)
    else:
        set_font(added, size, colour, bold=bold)
    if run.kind is RunKind.PLACEHOLDER:
        mark_placeholder(added)


def add_runs(
    paragraph: _Paragraph, runs: Sequence[TextRun], size: Length, *, bold: bool = False
) -> None:
    """Add each of ``runs`` to ``paragraph`` styled by its kind."""
    for run in runs:
        add_run(paragraph, run, size, bold=bold)


def _bullet(paragraph: _Paragraph) -> None:
    properties = paragraph._p.get_or_add_pPr()  # python-pptx has no bullet API
    properties.set("marL", str(BULLET_INDENT))
    properties.set("indent", str(-BULLET_INDENT))
    colour = OxmlElement("a:buClr")
    colour.append(_srgb(ACCENT))
    properties.append(colour)
    font = OxmlElement("a:buFont")
    font.set("typeface", FONT)
    char = OxmlElement("a:buChar")
    char.set("char", BULLET)
    properties.append(font)
    properties.append(char)


def _new_paragraph(frame: TextFrame) -> _Paragraph:
    paragraph: _Paragraph = frame.add_paragraph()  # type: ignore[no-untyped-call]  # python-pptx leaves it unannotated
    return paragraph


def write_paragraphs(frame: TextFrame, paragraphs: Sequence[Paragraph], size: Length) -> None:
    """Write ``paragraphs`` into ``frame``, bullets and all, at ``size``."""
    for index, paragraph in enumerate(paragraphs):
        target = frame.paragraphs[0] if index == 0 else _new_paragraph(frame)
        target.space_after = PARAGRAPH_GAP
        if paragraph.bullet:
            _bullet(target)
        add_runs(target, paragraph.runs, size)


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


type Line = tuple[str, Length] | None
"""A cell side's line colour and width; None for no line."""


def _side(name: str, line: Line) -> BaseOxmlElement:
    side = OxmlElement(name)
    if line is None:
        side.set("w", "0")
        side.append(OxmlElement("a:noFill"))
        return side
    colour, width = line
    side.set("w", str(width))
    side.append(solid_fill(colour))
    return side


def _lines(cell: _Cell, top: Line, bottom: Line) -> None:
    """No fill, no vertical lines, and ``top`` and ``bottom``; lines come before the fill."""
    cell.fill.background()  # type: ignore[no-untyped-call]  # python-pptx leaves it unannotated
    properties = cell._tc.get_or_add_tcPr()  # python-pptx has no border API
    for side in reversed((("a:lnL", None), ("a:lnR", None), ("a:lnT", top), ("a:lnB", bottom))):
        properties.insert(0, _side(*side))


def _status(paragraph: _Paragraph, chip: RagChip) -> None:
    """A dot in the status's colour, then its words in navy; no dot for a status with none."""
    if chip.status is not None:
        dot = paragraph.add_run()
        dot.text = STATUS_DOT
        set_font(dot, TABLE_SIZE, STATUS_COLOURS[chip.status])
    add_run(paragraph, TextRun(RunKind.TEXT, chip.label), TABLE_SIZE)
    add_runs(paragraph, chip.notes, TABLE_SIZE)


def _cell(cell: _Cell, content: Cell) -> None:
    paragraph = cell.text_frame.paragraphs[0]
    if isinstance(content, RagChip):
        _status(paragraph, content)
    else:
        add_runs(paragraph, content.runs, TABLE_SIZE)


def _widths(weights: Sequence[int], width: Length) -> list[Emu]:
    total = sum(weights)
    widths = [Emu(width * weight // total) for weight in weights]
    widths[-1] = Emu(width - sum(widths[:-1]))
    return widths


def draw_table(slide: Slide, block: TableBlock, left: Length, top: Length, width: Length) -> None:
    """Draw ``block``: slate capital headers over a navy line, grey lines between rows."""
    rows = 1 + len(block.rows)
    frame = slide.shapes.add_table(
        rows, len(block.header), left, top, width, Emu(ROW_HEIGHT * rows)
    )
    frame.name = "Table"
    table = frame.table
    table.first_row = True
    table.horz_banding = False
    style = table._tbl.get_or_add_tblPr().find(qn("a:tableStyleId"))  # no table-style API
    if style is not None:
        style.text = NO_STYLE_TABLE
    for index, column_width in enumerate(_widths(block.weights, width)):
        table.columns[index].width = column_width
    header_line, row_line = (NAVY, HEADER_RULE_WIDTH), (RULE_GREY, RULE_WIDTH)
    for index, heading in enumerate(block.header):
        cell = table.cell(0, index)
        _lines(cell, None, header_line)
        added = cell.text_frame.paragraphs[0].add_run()
        added.text = heading
        set_font(added, TABLE_SIZE, SLATE)
        capitals(added)
    for row_index, row in enumerate(block.rows, start=1):
        top_line = header_line if row_index == 1 else row_line
        for column_index, content in enumerate(row):
            cell = table.cell(row_index, column_index)
            _lines(cell, top_line, row_line)
            _cell(cell, content)
    for column_index in block.numeric_columns:
        for row_index in range(rows):
            table.cell(row_index, column_index).text_frame.paragraphs[0].alignment = PP_ALIGN.RIGHT


def draw_box(slide: Slide, box: Box, place: Place) -> None:
    """Draw ``box``: a grey-outlined text box with its bold heading, then its paragraphs.

    The heading is blue when the box is emphasised (the draft recommendation), else navy.
    """
    shape = text_shape(slide, place, "Box", BOX_INSET)
    frame: TextFrame = shape.text_frame
    shape.line.color.rgb = rgb(RULE_GREY)
    shape.line.width = RULE_WIDTH
    heading = frame.paragraphs[0]
    heading.space_after = PARAGRAPH_GAP
    colour = ACCENT if box.emphasis else NAVY
    add_run(heading, TextRun(RunKind.TEXT, box.heading), BODY_SIZE, bold=True, colour=colour)
    for paragraph in box.paragraphs:
        target = _new_paragraph(frame)
        target.space_after = PARAGRAPH_GAP
        if paragraph.bullet:
            _bullet(target)
        add_runs(target, paragraph.runs, BODY_SIZE)
