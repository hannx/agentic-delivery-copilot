"""How much text fits where on a SteerCo Pack slide: the one source of the layout budget.

Sizes are in layout units of 1/20 inch; the pptx theme turns them into inches, so the view
(which splits and refuses content) and the renderer (which draws it) use the same numbers.
Line counts are estimated from character counts per line at each text size, across the full
content width; a narrower box gets its share. The estimate is conservative: a box that
passes here leaves room in PowerPoint and Keynote.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Final, NoReturn

from delivery_copilot.domain.errors import PackTextTooLongError
from delivery_copilot.domain.pack_layouts import TextView

UNITS_PER_INCH: Final = 20
BODY_UNITS: Final = 98
"""Height of the slide body, between the title rule and the footer (4.9 in)."""
ROW_UNITS: Final = 9
"""A one-line table row, header included (0.45 in)."""
EXTRA_LINE_UNITS: Final = 4
"""Each further line of a wrapping table row (0.2 in)."""
LIST_LINE_UNITS: Final = 7
"""One line of a body-size list item, with its spacing (0.35 in)."""
SMALL_LIST_LINE_UNITS: Final = 6
"""One line of a table-size list item (0.3 in)."""
HEADING_UNITS: Final = 6
"""A list's small heading."""
GAP_UNITS: Final = 6
"""Space between a table and the list under it (0.3 in)."""
CARD_TOP_UNITS: Final = 36
"""Status cards take the top of the Executive summary body (four rows)."""
CARD_REASON_LINES: Final = 3
OPTION_UNITS: Final = 45
"""Height of one decision option's box (2.25 in)."""
QUESTION_LINES: Final = 2
ASK_LINES: Final = 3
TITLE_LINES: Final = 2
CELL_PADDING_CHARS: Final = 4
"""Characters lost to a table cell's inner margins."""
CITATION_SCALE: Final = (3, 4)
"""Citations are set smaller: four Citation characters take the room of three."""


class TextSize(Enum):
    """The pack's text sizes and how many characters each fits across the content width."""

    TITLE = 72
    BODY = 125
    TABLE = 145
    SMALL = 200


@dataclass(frozen=True)
class Area:
    """Where a text goes: its size and the share of the content width it gets."""

    size: TextSize
    share: tuple[int, int] = (1, 1)

    @property
    def chars_per_line(self) -> int:
        """Characters per line in this area."""
        numerator, denominator = self.share
        return max(1, self.size.value * numerator // denominator)


def lines(text: TextView, area: Area, padding: int = 0) -> int:
    """Estimated lines ``text`` (with its Citations) takes in ``area``."""
    scale, per = CITATION_SCALE
    citation = (len(text.citations) + len("  []")) * scale // per if text.citations else 0
    length = len(text.text) + citation
    width = max(1, area.chars_per_line - padding)
    return max(1, -(-length // width))


def refuse(what: str, slide: str) -> NoReturn:
    """Refuse a text that is too tall for a whole slide, so it cannot continue on the next.

    Raises:
        PackTextTooLongError: Always; the message names the text and its slide.
    """
    msg = f"a {what} on the {slide} slide is too long for a whole slide: shorten it"
    raise PackTextTooLongError(msg)


def require_fit(text: TextView, area: Area, max_lines: int, *, what: str, slide: str) -> int:
    """Return the lines ``text`` takes, or refuse it when it needs more than ``max_lines``.

    Raises:
        PackTextTooLongError: If the text cannot fit; the message names it and its slide.
    """
    needed = lines(text, area)
    if needed > max_lines:
        msg = (
            f"the {what} on the {slide} slide is too long to fit "
            f"({needed} lines, at most {max_lines}): shorten it"
        )
        raise PackTextTooLongError(msg)
    return needed


def row_units(row_lines: int) -> int:
    """Height of a table row of ``row_lines`` lines."""
    return ROW_UNITS + EXTRA_LINE_UNITS * (row_lines - 1)
