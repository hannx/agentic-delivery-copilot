"""The fictional SteerCo template built in code from the visual standard (Story 5.2)."""

from __future__ import annotations

import zipfile
from io import BytesIO
from xml.etree import ElementTree

from pptx import Presentation
from pptx.opc.constants import RELATIONSHIP_TYPE
from pptx.util import Inches

from delivery_contracts.steerco_style import SteercoStyle
from delivery_copilot.adapters.steerco_template import (
    APP_PROPERTIES_PART,
    FIXED_TIME,
    MARGIN_X,
    SLIDE_HEIGHT,
    SLIDE_WIDTH,
    UNBRANDED,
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


def test_the_theme_is_renamed_and_uses_the_style_fonts() -> None:
    branded = branded_theme(_blank_theme(), SteercoStyle()).decode()
    assert 'name="Quillmere Partners"' in branded
    for term in ("Office", "Calibri", "Microsoft", 'script="'):
        assert term not in branded
    major, minor = branded.split("<a:minorFont>")
    assert '<a:latin typeface="Georgia"/>' in major
    assert '<a:latin typeface="Arial"/>' in minor


def test_a_theme_without_a_brand_is_named_after_the_pack() -> None:
    branded = branded_theme(_blank_theme(), SteercoStyle(brand="")).decode()
    assert f'name="{UNBRANDED}"' in branded


def test_a_new_presentation_has_fixed_core_properties_and_no_product_name() -> None:
    prs = new_presentation("Steering Committee: Test", SteercoStyle())
    assert (prs.slide_width, prs.slide_height) == (SLIDE_WIDTH, SLIDE_HEIGHT)
    properties = prs.core_properties
    assert properties.title == "Steering Committee: Test"
    assert properties.author == properties.last_modified_by == "Quillmere Partners"
    assert properties.comments == ""
    assert properties.revision == 1
    assert properties.created == properties.modified == FIXED_TIME.replace(tzinfo=None)
    app = next(p for p in prs.part.package.iter_parts() if p.partname == APP_PROPERTIES_PART)
    assert b"Microsoft" not in app.blob
    assert b"Quillmere Partners" in app.blob


def test_a_new_presentation_saves_and_reopens() -> None:
    buffer = BytesIO()
    new_presentation("Steering Committee: Test", SteercoStyle()).save(buffer)
    reopened = Presentation(BytesIO(buffer.getvalue()))
    assert reopened.core_properties.title == "Steering Committee: Test"


def test_a_brand_with_xml_characters_is_escaped_in_the_file_properties() -> None:
    buffer = BytesIO()
    new_presentation("Steering Committee: Test", SteercoStyle(brand="Harbor & <Finch>")).save(
        buffer
    )
    with zipfile.ZipFile(BytesIO(buffer.getvalue())) as package:
        app = package.read("docProps/app.xml")
    root = ElementTree.fromstring(app)  # noqa: S314 - our own generated file
    names = [element.text for element in root.iter() if element.tag.endswith("Application")]
    assert names == ["Harbor & <Finch>"]
