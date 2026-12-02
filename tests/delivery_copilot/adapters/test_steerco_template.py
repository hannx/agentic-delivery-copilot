"""The fictional SteerCo template built in code from the visual standard (Story 5.2)."""

from __future__ import annotations

from io import BytesIO

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.util import Inches

from delivery_copilot.adapters.steerco_template import (
    APP_PROPERTIES_PART,
    BRAND,
    FIXED_TIME,
    MARGIN_X,
    SLIDE_HEIGHT,
    SLIDE_WIDTH,
    THEME_NAME,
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


def test_the_theme_is_renamed_and_uses_arial_only() -> None:
    blank = Presentation()
    theme = blank.slide_master.part.part_related_by(RELATIONSHIP_TYPE.THEME).blob
    branded = branded_theme(theme).decode()
    assert f'name="{THEME_NAME}"' in branded
    for term in ("Office", "Calibri", "Microsoft", 'script="'):
        assert term not in branded
    assert branded.count('<a:latin typeface="Arial"/>') == 2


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
