"""The fictional SteerCo template, built in code from the visual standard.

Everything here comes from ``docs/steerco-visual-standard.md``: the *Quillmere Partners*
palette (warm white, navy, one blue accent, Okabe-Ito status dots), Georgia titles and Arial
text at the standard's sizes (none under 12 pt), the 16:9 slide and its zones on the
12-column grid. :func:`new_presentation` starts from python-pptx's blank package and removes
every trace of a real brand: the theme and its colour, font and format schemes are renamed,
the theme colours are palette colours, the theme fonts are Georgia (titles) and Arial (body)
with no per-script fonts, the application properties are replaced and the core properties
are fixed (no author, no wall-clock time), so the same deck gives the same file.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Final, cast

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import PP_PLACEHOLDER
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.opc.oxml import serialize_part_xml
from pptx.opc.package import Part, XmlPart
from pptx.oxml import parse_xml
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.presentation import Presentation as PresentationFile
from pptx.util import Emu, Inches, Length, Pt

from delivery_contracts.answer_key import RagStatus

BRAND: Final = "Quillmere Partners"
"""The fictional consultancy; its wordmark appears on the cover only."""
WORDMARK: Final = "QUILLMERE"
THEME_NAME: Final = BRAND
FONT: Final = "Arial"
"""Every run but the titles."""
TITLE_FONT: Final = "Georgia"
"""Action, cover and divider titles: a serif that ships with macOS, Windows and Office."""

# --- colours (visual standard section 2), as hex RGB ---
BACKGROUND: Final = "FBFAF7"
"""Warm white: every slide but the divider."""
NAVY: Final = "14213A"
"""Titles, body, table text and status words; the divider's background."""
ACCENT: Final = "2D5BE3"
"""The one accent: section labels, bullets, the recommendation, the cover bar. Never a
status."""
SLATE: Final = "5A6472"
"""Footer, Citations, review notes, cover marking and table headers."""
RULE_GREY: Final = "C2C5C8"
"""The line under the title, table lines and box outlines."""
RUST: Final = "A84800"
"""The ``[Unverified]`` marker."""
WHITE: Final = "FFFFFF"
"""The divider's title only."""
STATUS_GREEN: Final = "009E73"
STATUS_AMBER: Final = "E69F00"
STATUS_RED: Final = "D55E00"
STATUS_COLOURS: Final = {
    RagStatus.GREEN: STATUS_GREEN,
    RagStatus.AMBER: STATUS_AMBER,
    RagStatus.RED: STATUS_RED,
}
"""The Okabe-Ito dot of each RAG Status; these colours appear on status dots only."""
PALETTE: Final = (
    BACKGROUND,
    NAVY,
    ACCENT,
    SLATE,
    RULE_GREY,
    RUST,
    STATUS_GREEN,
    STATUS_AMBER,
    STATUS_RED,
)
"""Every colour a slide may use, besides white on the divider."""
TEXT_ON_BACKGROUND: Final = (
    (NAVY, BACKGROUND),
    (ACCENT, BACKGROUND),
    (SLATE, BACKGROUND),
    (RUST, BACKGROUND),
    (WHITE, NAVY),
)
"""Every text colour on the background it is drawn on; each must reach WCAG AA (4.5:1).
Status dots are markers, not text: the words beside them carry the status."""

# --- type sizes (section 3) ---
COVER_TITLE_SIZE: Final = Pt(36)
COVER_LINE_SIZE: Final = Pt(16)
DIVIDER_TITLE_SIZE: Final = Pt(28)
TITLE_SIZE: Final = Pt(24)
BODY_SIZE: Final = Pt(14)
TABLE_SIZE: Final = Pt(12)
SMALL_SIZE: Final = Pt(12)
"""Footer, Citations, review notes, section labels and the cover marking: nothing is
smaller (SteerCo guideline section 8)."""
WORDMARK_SIZE: Final = Pt(14)
TEXT_SIZES: Final = (
    COVER_TITLE_SIZE,
    COVER_LINE_SIZE,
    DIVIDER_TITLE_SIZE,
    TITLE_SIZE,
    BODY_SIZE,
    TABLE_SIZE,
    SMALL_SIZE,
    WORDMARK_SIZE,
)
WORDMARK_SPACING: Final = 300
"""Letter spacing of the wordmark, in hundredths of a point."""
LABEL_SPACING: Final = 100
"""Letter spacing of the section labels, in hundredths of a point."""

# --- slide, margins, grid and zones (section 4) ---
SLIDE_WIDTH: Final = Emu(12192000)
"""13.333 in, PowerPoint's default widescreen."""
SLIDE_HEIGHT: Final = Emu(6858000)
"""7.5 in."""
MARGIN_X: Final = Inches(0.5)
GUTTER: Final = Inches(0.2)
COLUMNS: Final = 12
CONTENT_WIDTH: Final = Emu(SLIDE_WIDTH - 2 * MARGIN_X)
SECTION_TOP: Final = Inches(0.3)
SECTION_HEIGHT: Final = Inches(0.25)
"""The section label's zone, above the title, in the same place on every content slide."""
TITLE_TOP: Final = Inches(0.55)
TITLE_HEIGHT: Final = Inches(0.8)
RULE_Y: Final = Inches(1.4)
RULE_WIDTH: Final = Pt(1)
HEADER_RULE_WIDTH: Final = Pt(1.5)
"""The navy line under a table's header row."""
BODY_TOP: Final = Inches(1.55)
BODY_HEIGHT: Final = Inches(5.25)
FOOTER_TOP: Final = Inches(6.95)
FOOTER_HEIGHT: Final = Inches(0.35)
PAGE_NUMBER_WIDTH: Final = Inches(1)
COVER_BAR_WIDTH: Final = Inches(0.25)

FIXED_TIME: Final = datetime(2026, 1, 1, tzinfo=UTC)
"""Created and modified time of every deck, so no wall-clock time enters the file."""
TITLE_LAYOUT: Final = 5
"""The title-only layout of python-pptx's package: every slide is drawn on it, so each has a
real title placeholder (read by screen readers and the outline view)."""
APP_PROPERTIES: Final = (
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    '<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/'
    'extended-properties" xmlns:vt="http://schemas.openxmlformats.org/officeDocument/2006/'
    f'docPropsVTypes"><Application>{BRAND}</Application>'
    "<PresentationFormat>Widescreen</PresentationFormat></Properties>"
).encode()
"""The application properties part, replacing python-pptx's (which names a real product)."""
_NOTES_FURNITURE: Final = frozenset(
    {PP_PLACEHOLDER.HEADER, PP_PLACEHOLDER.DATE, PP_PLACEHOLDER.FOOTER}
)
APP_PROPERTIES_PART: Final = "/docProps/app.xml"


def rgb(hex_rgb: str) -> RGBColor:
    """Return the python-pptx colour of a hex RGB string such as ``1B1F24``."""
    colour: RGBColor = RGBColor.from_string(hex_rgb)  # type: ignore[no-untyped-call]  # python-pptx leaves RGBColor unannotated
    return colour


def column_span(first: int, count: int) -> tuple[Length, Length]:
    """Return the left edge and width of ``count`` grid columns from column ``first`` (0-11)."""
    column = (CONTENT_WIDTH - (COLUMNS - 1) * GUTTER) / COLUMNS
    left = MARGIN_X + first * (column + GUTTER)
    width = count * column + (count - 1) * GUTTER
    return Emu(round(left)), Emu(round(width))


THEME_COLOURS: Final = {
    "dk1": NAVY,
    "lt1": BACKGROUND,
    "dk2": NAVY,
    "lt2": BACKGROUND,
    "accent1": ACCENT,
    "accent2": SLATE,
    "accent3": RULE_GREY,
    "accent4": STATUS_GREEN,
    "accent5": STATUS_AMBER,
    "accent6": STATUS_RED,
    "hlink": ACCENT,
    "folHlink": SLATE,
}
"""Every theme colour slot, set to a palette colour (system colours replaced too)."""
THEME_FONTS: Final = {qn("a:majorFont"): TITLE_FONT, qn("a:minorFont"): FONT}
"""The theme's title (major) and body (minor) fonts."""


def branded_theme(theme_xml: bytes) -> bytes:
    """Return the theme renamed to the fictional brand, in palette colours, Georgia and Arial."""
    theme = parse_xml(theme_xml)
    theme.set("name", THEME_NAME)
    elements = theme.find(qn("a:themeElements"))
    for scheme in ("a:clrScheme", "a:fontScheme", "a:fmtScheme"):
        elements.find(qn(scheme)).set("name", BRAND)
    for slot, colour in THEME_COLOURS.items():
        holder = elements.find(qn("a:clrScheme")).find(qn(f"a:{slot}"))
        for old in list(holder):
            holder.remove(old)
        value = OxmlElement("a:srgbClr")
        value.set("val", colour)
        holder.append(value)
    for font_group in elements.find(qn("a:fontScheme")):
        for font in list(font_group):
            if font.tag == qn("a:font"):
                font_group.remove(font)
            elif font.tag == qn("a:latin"):
                font.set("typeface", THEME_FONTS[font_group.tag])
    return serialize_part_xml(theme)


def _part(prs: PresentationFile, partname: str) -> Part:
    for part in prs.part.package.iter_parts():
        if part.partname == partname:
            return part
    msg = f"the blank package has no part {partname}"  # pragma: no cover - fixed package
    raise LookupError(msg)  # pragma: no cover


def brand_notes_master(prs: PresentationFile) -> None:
    """Rename the notes master's theme and drop its header, date and footer placeholders.

    python-pptx adds the notes master with the first speaker notes, from its own template.
    """
    master = prs.notes_master
    theme = cast(XmlPart, master.part.part_related_by(RELATIONSHIP_TYPE.THEME))
    theme._element = parse_xml(branded_theme(theme.blob))  # the part has no setter
    for shape in list(master.placeholders):
        if shape.placeholder_format.type in _NOTES_FURNITURE:
            shape._element.getparent().remove(shape._element)


def new_presentation(title: str) -> PresentationFile:
    """Return an empty 16:9 presentation on the fictional template, titled ``title``."""
    prs = Presentation()
    prs.slide_width = SLIDE_WIDTH
    prs.slide_height = SLIDE_HEIGHT
    theme = prs.slide_master.part.part_related_by(RELATIONSHIP_TYPE.THEME)
    theme.blob = branded_theme(theme.blob)
    _part(prs, APP_PROPERTIES_PART).blob = APP_PROPERTIES
    properties = prs.core_properties
    properties.title = title
    properties.subject = "SteerCo Pack"
    properties.author = BRAND
    properties.last_modified_by = BRAND
    properties.comments = ""
    properties.keywords = ""
    properties.category = ""
    properties.revision = 1
    properties.created = FIXED_TIME
    properties.modified = FIXED_TIME
    return prs
