"""Drawing blocks of the SteerCo Pack: styled runs, paragraphs, text boxes, tables and boxes.

Each run kind has one style (visual standard sections 3 and 8): text in Ink at the block's
size; Citations and review notes 9 pt Slate; placeholders highlighted in Lilac
(``a:highlight`` is put before ``a:latin`` to keep the schema order); ``[Unverified]`` in
Rust. Every run is Arial. A status chip is a table cell filled with its Okabe-Ito colour,
the word in bold Ink; tables have a Plum header row, Lilac alternate rows and Mist lines.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from pptx.dml.fill import FillFormat
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.shapes.autoshape import Shape
from pptx.slide import Slide
from pptx.table import _Cell
from pptx.text.text import TextFrame, _Paragraph, _Run
from pptx.util import Emu, Inches, Length, Pt

from delivery_contracts.answer_key import RagStatus
from delivery_copilot.adapters.steerco_template import (
    BLUISH_GREEN,
    BODY_SIZE,
    CHIP_SIZE,
    FONT,
    INK,
    LILAC,
    MIST,
    ORANGE,
    PLUM,
    RULE_WIDTH,
    RUST,
    SLATE,
    SMALL_SIZE,
    TABLE_SIZE,
    VERMILLION,
    WHITE,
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

CHIP_FILL: Final = {
    RagStatus.RED: VERMILLION,
    RagStatus.AMBER: ORANGE,
    RagStatus.GREEN: BLUISH_GREEN,
}
"""The Okabe-Ito fill of each RAG Status (visual standard section 2)."""
SMALL_KINDS: Final = frozenset({RunKind.CITATION, RunKind.REVIEW_NOTE})
ROW_HEIGHT: Final = Inches(0.4)
PARAGRAPH_GAP: Final = Pt(6)
BULLET: Final = "\N{BULLET}"
BULLET_INDENT: Final = Inches(0.25)
BOX_INSET: Final = Inches(0.1)
NO_INSET: Final = Emu(0)


# --- runs and paragraphs ---


def set_font(run: _Run, size: Length, colour: str, *, bold: bool = False) -> None:
    """Style ``run``: Arial at ``size`` in ``colour``, bold or not."""
    font = run.font
    font.size = size
    font.bold = bold
    font.color.rgb = rgb(colour)
    font.name = FONT


def highlight(run: _Run) -> None:
    """Highlight ``run`` in Lilac; ``a:highlight`` goes before ``a:latin`` (schema order)."""
    properties = run._r.get_or_add_rPr()  # python-pptx has no highlight API
    mark = OxmlElement("a:highlight")
    colour = OxmlElement("a:srgbClr")
    colour.set("val", LILAC)
    mark.append(colour)
    properties.find(qn("a:latin")).addprevious(mark)


def add_run(paragraph: _Paragraph, run: TextRun, size: Length, *, bold: bool = False) -> None:
    """Add ``run`` to ``paragraph`` styled by its kind; text runs at ``size``."""
    added = paragraph.add_run()
    added.text = run.text
    if run.kind in SMALL_KINDS:
        set_font(added, SMALL_SIZE, SLATE)
    elif run.kind is RunKind.UNVERIFIED:
        set_font(added, size, RUST, bold=bold)
    else:
        set_font(added, size, INK, bold=bold)
    if run.kind is RunKind.PLACEHOLDER:
        highlight(added)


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


def _border(cell: _Cell) -> None:
    """Mist lines on all four sides; line elements come before the fill (schema order)."""
    properties = cell._tc.get_or_add_tcPr()  # python-pptx has no border API
    for side in ("a:lnB", "a:lnT", "a:lnR", "a:lnL"):
        line = OxmlElement(side)
        line.set("w", str(RULE_WIDTH))
        fill = OxmlElement("a:solidFill")
        colour = OxmlElement("a:srgbClr")
        colour.set("val", MIST)
        fill.append(colour)
        line.append(fill)
        properties.insert(0, line)


def _fill(cell: _Cell, colour: str) -> None:
    solid(cell.fill, colour)
    _border(cell)


def _cell(cell: _Cell, content: Cell, row_colour: str) -> None:
    paragraph = cell.text_frame.paragraphs[0]
    if isinstance(content, RagChip):
        _fill(cell, WHITE if content.status is None else CHIP_FILL[content.status])
        add_run(paragraph, TextRun(RunKind.TEXT, content.label), CHIP_SIZE, bold=True)
        add_runs(paragraph, content.notes, CHIP_SIZE)
        return
    _fill(cell, row_colour)
    add_runs(paragraph, content.runs, TABLE_SIZE)


def _widths(weights: Sequence[int], width: Length) -> list[Emu]:
    total = sum(weights)
    widths = [Emu(width * weight // total) for weight in weights]
    widths[-1] = Emu(width - sum(widths[:-1]))
    return widths


def draw_table(slide: Slide, block: TableBlock, left: Length, top: Length, width: Length) -> None:
    """Draw ``block`` with a Plum header row, Lilac alternate rows and Mist lines."""
    rows = 1 + len(block.rows)
    frame = slide.shapes.add_table(
        rows, len(block.header), left, top, width, Emu(ROW_HEIGHT * rows)
    )
    frame.name = "Table"
    table = frame.table
    table.first_row = True
    table.horz_banding = False
    for index, column_width in enumerate(_widths(block.weights, width)):
        table.columns[index].width = column_width
    for index, heading in enumerate(block.header):
        cell = table.cell(0, index)
        _fill(cell, PLUM)
        added = cell.text_frame.paragraphs[0].add_run()
        added.text = heading
        set_font(added, TABLE_SIZE, WHITE, bold=True)
    for row_index, row in enumerate(block.rows, start=1):
        colour = LILAC if row_index % 2 == 0 else WHITE
        for column_index, content in enumerate(row):
            _cell(table.cell(row_index, column_index), content, colour)


def draw_box(slide: Slide, box: Box, place: Place) -> None:
    """Draw ``box``: a Mist-bordered text box with its bold heading, then its paragraphs."""
    shape = text_shape(slide, place, "Box", BOX_INSET)
    frame: TextFrame = shape.text_frame
    shape.line.color.rgb = rgb(MIST)
    shape.line.width = RULE_WIDTH
    heading = frame.paragraphs[0]
    heading.space_after = PARAGRAPH_GAP
    add_run(heading, TextRun(RunKind.TEXT, box.heading), BODY_SIZE, bold=True)
    for paragraph in box.paragraphs:
        target = _new_paragraph(frame)
        target.space_after = PARAGRAPH_GAP
        if paragraph.bullet:
            _bullet(target)
        add_runs(target, paragraph.runs, BODY_SIZE)
