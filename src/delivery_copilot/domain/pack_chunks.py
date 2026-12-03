"""Splitting SteerCo Pack tables and lists over slides so no text overflows (FR-18, Story 5.2).

Tables split by estimated row height and at most :data:`ROWS_PER_TABLE_SLIDE` rows; lists
split by estimated item height. Later parts are continuation slides whose title ends
"(cont.)". A single row or item too tall for a whole slide is refused, never cut.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.pack_fit import (
    BODY_UNITS,
    CELL_PADDING_CHARS,
    GAP_UNITS,
    HEADING_UNITS,
    LIST_LINE_UNITS,
    ROW_UNITS,
    SMALL_LIST_LINE_UNITS,
    Area,
    TextSize,
    lines,
    refuse,
    row_units,
)
from delivery_copilot.domain.pack_layouts import (
    CellView,
    Layout,
    ListColumn,
    ListLayout,
    TableLayout,
    TextView,
)

ROWS_PER_TABLE_SLIDE: Final = 7
"""At most this many table rows per slide, however short, so tables stay readable."""
CONTINUED: Final = " (cont.)"
NONE_THIS_PERIOD: Final = "None this period"


@dataclass(frozen=True)
class Part:
    """One slide's share of a split table or list, before titles and numbering."""

    layout: Layout
    continued: bool


@dataclass(frozen=True)
class Table:
    """A table to split: header texts, relative widths, rows, and a list to put under it."""

    headers: tuple[str, ...]
    widths: tuple[int, ...]
    rows: Sequence[tuple[CellView, ...]]
    list_heading: str = ""
    list_items: tuple[TextView, ...] = ()


def continued_title(title: TextView) -> TextView:
    """The title of a continuation slide."""
    return TextView(title.text + CONTINUED, title.citations)


def _row_lines(row: tuple[CellView, ...], widths: tuple[int, ...]) -> int:
    total = sum(widths)
    return max(
        lines(cell.text, Area(TextSize.TABLE, (width, total)), CELL_PADDING_CHARS)
        for cell, width in zip(row, widths, strict=True)
    )


def _table_chunks(table: Table, slide: str) -> list[tuple[list[tuple[CellView, ...]], list[int]]]:
    chunks: list[tuple[list[tuple[CellView, ...]], list[int]]] = [([], [])]
    for row in table.rows:
        needed = _row_lines(row, table.widths)
        if ROW_UNITS + row_units(needed) > BODY_UNITS:
            refuse("table row", slide)
        rows, counts = chunks[-1]
        used = ROW_UNITS + sum(row_units(count) for count in counts)
        if rows and (len(rows) == ROWS_PER_TABLE_SLIDE or used + row_units(needed) > BODY_UNITS):
            chunks.append(([], []))
            rows, counts = chunks[-1]
        rows.append(row)
        counts.append(needed)
    return chunks


def _list_units(items: Sequence[TextView], area: Area, line_units: int) -> int:
    return sum(lines(item, area) * line_units for item in items)


def split_table(table: Table, slide: str) -> list[Part]:
    """Split ``table`` over slides; the list goes under the last part if it fits, else after.

    Raises:
        PackTextTooLongError: If one row is too tall for a whole slide.
    """
    rows = list(table.rows)
    if not rows:
        blank = tuple(CellView(TextView("")) for _ in table.headers[1:])
        rows = [(CellView(TextView(NONE_THIS_PERIOD)), *blank)]
    chunks = _table_chunks(Table(table.headers, table.widths, rows), slide)
    parts = [
        Part(TableLayout(table.headers, table.widths, tuple(chunk), tuple(counts)), number > 0)
        for number, (chunk, counts) in enumerate(chunks)
    ]
    if not table.list_items:
        return parts
    last = parts[-1].layout
    assert isinstance(last, TableLayout)  # noqa: S101 - built just above
    used = ROW_UNITS + sum(row_units(count) for count in last.row_lines)
    area = Area(TextSize.TABLE)
    if (
        used
        + GAP_UNITS
        + HEADING_UNITS
        + _list_units(table.list_items, area, SMALL_LIST_LINE_UNITS)
        <= BODY_UNITS
    ):
        layout = TableLayout(
            last.headers,
            last.widths,
            last.rows,
            last.row_lines,
            table.list_heading,
            table.list_items,
        )
        return [*parts[:-1], Part(layout, parts[-1].continued)]
    columns = (ListColumn(table.list_heading, table.list_items),)
    return parts + [Part(layout, True) for layout in split_lists(columns, slide)]


def _column_chunks(column: ListColumn, area: Area, slide: str) -> list[tuple[TextView, ...]]:
    heading = HEADING_UNITS if column.heading else 0
    chunks: list[list[TextView]] = [[]]
    used = heading
    for item in column.items:
        units = lines(item, area) * LIST_LINE_UNITS
        if heading + units > BODY_UNITS:
            refuse("list item", slide)
        if chunks[-1] and used + units > BODY_UNITS:
            chunks.append([])
            used = heading
        chunks[-1].append(item)
        used += units
    return [tuple(chunk) for chunk in chunks]


def split_lists(columns: tuple[ListColumn, ...], slide: str) -> list[ListLayout]:
    """Split side-by-side lists over slides, each column by its own height budget.

    Raises:
        PackTextTooLongError: If one item is too tall for a whole slide.
    """
    count = len(columns)
    chunked = [_column_chunks(column, Area(TextSize.BODY, (1, count)), slide) for column in columns]
    slides = max(len(chunks) for chunks in chunked)
    return [
        ListLayout(
            tuple(
                ListColumn(column.heading, chunks[number] if number < len(chunks) else ())
                for column, chunks in zip(columns, chunked, strict=True)
            )
        )
        for number in range(slides)
    ]
