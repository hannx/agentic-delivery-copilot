"""The fictional SteerCo Pack template: the owner-approved visual standard as constants.

Classic consulting style (decided 2026-12-03, docs/pack-visual-standard.md): white content
slides, navy cover, one blue accent, Georgia titles and Arial body text, which every Windows
and Mac machine has, so the deck looks the same everywhere. No real branding.
"""

from __future__ import annotations

from typing import Final

from pptx.util import Emu, Inches, Length, Pt

from delivery_copilot.domain import pack_fit as fit

BRAND: Final = "Northwind Advisory"
"""The fictional firm on the cover; no logo."""

SLIDE_WIDTH: Final = Emu(12192000)
SLIDE_HEIGHT: Final = Emu(6858000)
"""16:9, 13.33 x 7.5 inches."""

NAVY: Final = "0B2545"
ACCENT: Final = "1F5AA6"
LIGHT_ACCENT: Final = "8DA9C4"
BODY: Final = "262626"
MUTED: Final = "7F7F7F"
RULE: Final = "D9D9D9"
HEADER_FILL: Final = "F2F2F2"
WHITE: Final = "FFFFFF"
RAG_COLOURS: Final = {
    "Green": "2E7D4F",
    "Amber": "E0A100",
    "Red": "C0392B",
    "Cannot assess": "A6A6A6",
}
"""RAG dot colours; the word is always shown too, never colour alone."""

TITLE_FONT: Final = "Georgia"
BODY_FONT: Final = "Arial"

COVER_TITLE_SIZE: Final = Pt(40)
TITLE_SIZE: Final = Pt(24)
SECTION_SIZE: Final = Pt(11)
BODY_SIZE: Final = Pt(14)
TABLE_SIZE: Final = Pt(12)
SMALL_SIZE: Final = Pt(9)
"""Footer and Citations."""

_EMU_PER_UNIT: Final = Emu(Inches(1) // fit.UNITS_PER_INCH)


def units(count: int) -> Length:
    """Layout units of :mod:`pack_fit` (1/20 inch) in EMU: one budget for view and renderer."""
    return Emu(count * _EMU_PER_UNIT)


def row_height(lines: int) -> Length:
    """Height of a table row of ``lines`` lines, as the view budgeted it."""
    return units(fit.row_units(lines))


MARGIN: Final = Inches(0.6)
CONTENT_WIDTH: Final = Emu(SLIDE_WIDTH - 2 * MARGIN)
SECTION_TOP: Final = Inches(0.35)
TITLE_TOP: Final = Inches(0.65)
TITLE_HEIGHT: Final = Inches(0.9)
RULE_TOP: Final = Inches(1.6)
BODY_TOP: Final = Inches(1.85)
BODY_BOTTOM: Final = Emu(BODY_TOP + units(fit.BODY_UNITS))
FOOTER_TOP: Final = Inches(6.95)
LINE_HEIGHT: Final = Inches(0.3)
ROW_HEIGHT: Final = units(fit.ROW_UNITS)
GAP: Final = units(fit.GAP_UNITS)
CARDS_HEIGHT: Final = units(fit.CARD_TOP_UNITS)
OPTION_HEIGHT: Final = units(fit.OPTION_UNITS)
HEADING_HEIGHT: Final = units(fit.HEADING_UNITS)

RULE_HAIRLINE: Final = Emu(12700)
"""The thin navy rule under each title (1 pt)."""
RULE_THIN: Final = Emu(25400)
"""Top rule of a status card or an option (2 pt)."""
RULE_THICK: Final = Emu(57150)
"""Top rule of the recommended option (4.5 pt): the Draft recommendation stands out."""
DOT_SIZE: Final = Emu(LINE_HEIGHT // 2)
COVER_TITLE_TOP: Final = Emu(SLIDE_HEIGHT * 38 // 100)
