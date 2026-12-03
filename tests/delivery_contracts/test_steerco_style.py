"""Tests for the SteerCo Pack style: brand, fonts and colour scheme the DM sets before rendering."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.steerco_style import (
    TEXT_CONTRAST,
    SteercoColours,
    SteercoFonts,
    SteercoStyle,
    contrast_ratio,
)


def test_the_default_is_the_classic_consulting_look() -> None:
    style = SteercoStyle()
    assert style.brand == "Quillmere Partners"
    assert (style.fonts.title, style.fonts.body) == ("Georgia", "Arial")
    colours = style.colours
    assert (colours.title, colours.primary, colours.tint) == ("0B2545", "0B2545", "EEF2F8")
    assert (colours.text, colours.muted, colours.warning) == ("1B1F24", "5A6472", "A84800")
    assert (style.rag.red, style.rag.amber, style.rag.green) == ("E06A1A", "E69F00", "009E73")


def test_colours_accept_one_leading_hash_and_lower_case() -> None:
    assert SteercoColours(primary="#5b3f8c").primary == "5B3F8C"


@pytest.mark.parametrize("value", ["1F5AA", "GG0000", "red", "#12345678", "", "##1F5AA6"])
def test_a_colour_that_is_not_six_hex_digits_is_refused(value: str) -> None:
    with pytest.raises(ValidationError, match="primary"):
        SteercoColours(primary=value)


@pytest.mark.parametrize("value", ["", "   ", "x" * 65, "Arial\nBlack"])
def test_a_font_name_is_a_short_single_line(value: str) -> None:
    with pytest.raises(ValidationError):
        SteercoFonts(title=value)


@pytest.mark.parametrize("value", ["Harbor\nFinch", "Tab\there", "x" * 61])
def test_the_brand_is_one_short_line(value: str) -> None:
    with pytest.raises(ValidationError, match="brand"):
        SteercoStyle(brand=value)


def test_a_blank_brand_means_no_brand() -> None:
    assert SteercoStyle(brand="   ").brand == ""


def test_unknown_keys_are_refused() -> None:
    with pytest.raises(ValidationError):
        SteercoStyle.model_validate({"colours": {"primery": "112233"}})


def test_contrast_ratio_matches_wcag_examples() -> None:
    assert contrast_ratio("000000", "FFFFFF") == pytest.approx(21.0)
    assert contrast_ratio("FFFFFF", "FFFFFF") == pytest.approx(1.0)
    assert contrast_ratio("777777", "FFFFFF") == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize(
    ("colours", "name"),
    [
        ({"text": "BBBBBB"}, "text"),
        ({"tint": "6A7A8A"}, "text"),
        ({"title": "8A9AB0"}, "title"),
        ({"on_primary": "1B2A3A"}, "on_primary"),
        ({"muted": "7A8494"}, "muted"),
        ({"tint": "D0D8E4"}, "muted"),
        ({"warning": "E0A070"}, "warning"),
        ({"background": "222222"}, "text"),
        ({"primary": "B0C4DE"}, "primary"),
        ({"tint": "D0D8E4"}, "warning"),
    ],
    ids=[
        "body-text",
        "text-on-tint",
        "titles",
        "table-header-text",
        "small-grey-text",
        "grey-on-tint",
        "unverified-marker",
        "dark-background",
        "pale-wordmark",
        "warning-on-tint",
    ],
)
def test_text_colours_need_wcag_aa_normal_text_contrast(colours: dict[str, str], name: str) -> None:
    with pytest.raises(ValidationError, match=rf"colours\.{name} .*below 4\.5:1"):
        SteercoStyle.model_validate({"colours": colours})


@pytest.mark.parametrize(
    ("name", "fill"), [("red", "8A3A10"), ("amber", "7A6000"), ("green", "0E8C6B")]
)
def test_rag_label_text_needs_contrast_on_each_chip(name: str, fill: str) -> None:
    with pytest.raises(ValidationError, match=rf"text #1B1F24 on rag\.{name} #{fill}"):
        SteercoStyle.model_validate({"rag": {name: fill}})


def test_the_message_gives_the_ratio_rounded_down_to_two_decimals() -> None:
    with pytest.raises(
        ValidationError,
        match=r"colours\.text #EEEEEE on background #FFFFFF has contrast 1\.16:1, below 4\.5:1",
    ):
        SteercoColours(text="EEEEEE")
    with pytest.raises(ValidationError, match=r"contrast 4\.47:1, below 4\.5:1"):
        SteercoColours(text="777777")


def test_every_hard_to_read_colour_is_named_at_once() -> None:
    with pytest.raises(ValidationError) as error:
        SteercoColours(text="EEEEEE", muted="DDDDDD")
    assert "colours.text" in str(error.value)
    assert "colours.muted" in str(error.value)


def test_the_default_passes_its_own_contrast_rule() -> None:
    style = SteercoStyle()
    assert contrast_ratio(style.colours.muted, style.colours.tint) >= TEXT_CONTRAST


def test_fonts_the_layout_was_not_checked_with_are_listed() -> None:
    assert SteercoStyle().untested_fonts() == ()
    narrow = SteercoStyle.model_validate({"fonts": {"title": "cambria", "body": "Calibri"}})
    assert narrow.untested_fonts() == ()
    wide = SteercoStyle.model_validate({"fonts": {"title": "Verdana", "body": "Verdana"}})
    assert wide.untested_fonts() == ("Verdana",)


def test_a_serif_title_font_is_not_checked_as_a_body_font() -> None:
    style = SteercoStyle.model_validate({"fonts": {"title": "Georgia", "body": "Georgia"}})
    assert style.untested_fonts() == ("Georgia",)


def test_a_placeholder_in_a_title_needs_contrast_on_its_highlight() -> None:
    with pytest.raises(ValidationError, match=r"colours\.title #5A6A7A on tint #C8D2E0"):
        SteercoColours(title="5A6A7A", tint="C8D2E0", muted="3A4452", text="1B1F24")


def test_the_wordmark_is_separate_from_the_firm_name() -> None:
    style = SteercoStyle()
    assert (style.brand, style.wordmark) == ("Quillmere Partners", "QUILLMERE")
    assert SteercoStyle(wordmark="  ").wordmark == ""


@pytest.mark.parametrize("value", ["Bad\ufffeName", "Bad\x7fName"])
def test_names_that_cannot_be_written_to_the_file_are_refused(value: str) -> None:
    with pytest.raises(ValidationError):
        SteercoStyle(brand=value)
    with pytest.raises(ValidationError):
        SteercoStyle(wordmark=value)
    with pytest.raises(ValidationError):
        SteercoFonts(body=value)
