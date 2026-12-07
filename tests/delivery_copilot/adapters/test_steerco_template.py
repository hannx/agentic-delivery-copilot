"""The fictional SteerCo template built in code from the visual standard (Story 5.2)."""

from __future__ import annotations

import re
from io import BytesIO

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.util import Inches, Pt

from delivery_copilot.adapters.steerco_template import (
    ACCENT,
    APP_PROPERTIES_PART,
    BRAND,
    FIXED_TIME,
    FONT,
    MARGIN_X,
    PALETTE,
    SLIDE_HEIGHT,
    SLIDE_WIDTH,
    SMALL_SIZE,
    STATUS_COLOURS,
    TEXT_ON_BACKGROUND,
    TEXT_SIZES,
    THEME_NAME,
    TITLE_FONT,
    branded_theme,
    column_span,
    new_presentation,
    rgb,
)

EMU_PER_INCH = 914400


def test_the_slide_is_16_by_9_at_13_333_by_7_5_inches() -> None:
    assert round(SLIDE_WIDTH / EMU_PER_INCH, 3) == 13.333
    assert SLIDE_HEIGHT / EMU_PER_INCH == 7.5


def test_grid_columns_snap_to_the_margins_and_gutters() -> None:
    left, width = column_span(0, 12)
    assert left == MARGIN_X
    assert abs((left + width) - (SLIDE_WIDTH - MARGIN_X)) <= 1
    main_left, main_width = column_span(0, 8)
    side_left, side_width = column_span(8, 4)
    assert abs(side_left - (main_left + main_width) - Inches(0.2)) <= 1
    assert abs(side_left + side_width - (left + width)) <= 1


def test_rgb_reads_a_hex_colour() -> None:
    assert str(rgb("5B3F8C")) == "5B3F8C"


def _blank_theme() -> bytes:
    blank = Presentation()
    theme: bytes = blank.slide_master.part.part_related_by(RELATIONSHIP_TYPE.THEME).blob
    return theme


def test_the_theme_is_renamed_with_georgia_titles_and_arial_body() -> None:
    branded = branded_theme(_blank_theme()).decode()
    assert f'name="{THEME_NAME}"' in branded
    for term in ("Office", "Calibri", "Microsoft", 'script="'):
        assert term not in branded
    major = re.search(r"<a:majorFont>(.*?)</a:majorFont>", branded)
    minor = re.search(r"<a:minorFont>(.*?)</a:minorFont>", branded)
    assert major is not None
    assert minor is not None
    assert '<a:latin typeface="Georgia"/>' in major.group(1)
    assert '<a:latin typeface="Arial"/>' in minor.group(1)
    assert (TITLE_FONT, FONT) == ("Georgia", "Arial")


def test_the_theme_colour_scheme_holds_palette_colours_only() -> None:
    branded = branded_theme(_blank_theme()).decode()
    scheme = re.search(r"<a:clrScheme [^>]*>(.*?)</a:clrScheme>", branded)
    assert scheme is not None
    assert "sysClr" not in scheme.group(1)
    colours = re.findall(r'srgbClr val="([0-9A-F]{6})"', scheme.group(1))
    assert len(colours) == 12
    assert set(colours) <= set(PALETTE)


def _luminance(hex_rgb: str) -> float:
    """WCAG 2.1 relative luminance of a hex RGB colour."""
    channels = [int(hex_rgb[i : i + 2], 16) / 255 for i in (0, 2, 4)]
    linear = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in channels]
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2]


def _contrast(foreground: str, background: str) -> float:
    light, dark = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (light + 0.05) / (dark + 0.05)


def test_the_contrast_formula_matches_known_wcag_values() -> None:
    assert round(_contrast("000000", "FFFFFF"), 1) == 21.0
    assert round(_contrast("767676", "FFFFFF"), 2) == 4.54


def test_every_text_colour_meets_wcag_aa_on_its_background() -> None:
    assert len(TEXT_ON_BACKGROUND) >= 5
    for foreground, background in TEXT_ON_BACKGROUND:
        assert _contrast(foreground, background) >= 4.5, (foreground, background)


def test_status_colours_are_the_okabe_ito_dots_and_never_the_accent() -> None:
    assert set(STATUS_COLOURS.values()) == {"009E73", "E69F00", "D55E00"}
    assert ACCENT not in STATUS_COLOURS.values()
    assert all(text not in STATUS_COLOURS.values() for text, _ in TEXT_ON_BACKGROUND)


def test_no_text_size_is_under_12_pt() -> None:
    assert min(TEXT_SIZES) == Pt(12)
    assert Pt(12) == SMALL_SIZE


def test_a_new_presentation_has_fixed_core_properties_and_no_product_name() -> None:
    prs = new_presentation("Steering Committee: Test")
    assert (prs.slide_width, prs.slide_height) == (SLIDE_WIDTH, SLIDE_HEIGHT)
    properties = prs.core_properties
    assert properties.title == "Steering Committee: Test"
    assert properties.author == properties.last_modified_by == BRAND
    assert properties.comments == ""
    assert properties.revision == 1
    assert properties.created == properties.modified == FIXED_TIME.replace(tzinfo=None)
    app = next(p for p in prs.part.package.iter_parts() if p.partname == APP_PROPERTIES_PART)
    assert b"Microsoft" not in app.blob
    assert BRAND.encode() in app.blob


def test_a_new_presentation_saves_and_reopens() -> None:
    buffer = BytesIO()
    new_presentation("Steering Committee: Test").save(buffer)
    reopened = Presentation(BytesIO(buffer.getvalue()))
    assert reopened.core_properties.title == "Steering Committee: Test"
