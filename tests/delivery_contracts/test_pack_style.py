"""Tests for the SteerCo Pack style: brand, fonts and colour scheme the DM sets (Story 5.2)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.pack_style import PackColours, PackFonts, PackStyle, contrast_ratio


def test_default_style_is_the_owner_approved_consulting_standard() -> None:
    style = PackStyle()
    assert style.brand == "Northwind Advisory"
    assert (style.fonts.title, style.fonts.body) == ("Georgia", "Arial")
    assert style.colours.primary == "0B2545"
    assert style.colours.accent == "1F5AA6"
    assert style.colours.background == "FFFFFF"
    assert style.rag.green == "2E7D4F"


def test_colours_accept_a_leading_hash_and_lower_case() -> None:
    colours = PackColours(accent="#1f5aa6")
    assert colours.accent == "1F5AA6"


@pytest.mark.parametrize("value", ["1F5AA", "GG0000", "red", "#12345678", ""])
def test_a_colour_that_is_not_six_hex_digits_is_refused(value: str) -> None:
    with pytest.raises(ValidationError, match="accent"):
        PackColours(accent=value)


@pytest.mark.parametrize("value", ["", "   ", "x" * 65, "Arial\nBlack"])
def test_a_font_name_must_be_a_short_single_line(value: str) -> None:
    with pytest.raises(ValidationError):
        PackFonts(title=value)


def test_unknown_style_keys_are_refused() -> None:
    with pytest.raises(ValidationError):
        PackStyle.model_validate({"colours": {"primery": "112233"}})


def test_contrast_ratio_matches_wcag_examples() -> None:
    assert contrast_ratio("000000", "FFFFFF") == pytest.approx(21.0)
    assert contrast_ratio("FFFFFF", "FFFFFF") == pytest.approx(1.0)
    assert contrast_ratio("777777", "FFFFFF") == pytest.approx(4.48, abs=0.01)


@pytest.mark.parametrize(
    ("colours", "names"),
    [
        ({"text": "BBBBBB"}, "text"),
        ({"primary": "E0E0E0"}, "primary"),
        ({"cover_text": "0C2646"}, "cover_text"),
        ({"background": "222222"}, "text"),
        ({"table_header": "8C8C8C"}, "muted"),
        ({"accent_light": "1A3050"}, "accent_light"),
    ],
    ids=["body-text", "titles", "cover-text", "dark-background", "table-header", "cover-subtitle"],
)
def test_colours_that_would_be_hard_to_read_are_refused(
    colours: dict[str, str], names: str
) -> None:
    with pytest.raises(ValidationError, match=f"{names}.*contrast"):
        PackStyle.model_validate({"colours": colours})


def test_a_dark_scheme_with_enough_contrast_is_accepted() -> None:
    style = PackStyle.model_validate(
        {
            "colours": {
                "background": "1E1E1E",
                "text": "F2F2F2",
                "primary": "FFFFFF",
                "muted": "A6A6A6",
                "accent": "6FA8DC",
                "cover_text": "0B2545",
                "accent_light": "1F5AA6",
                "table_header": "333333",
            }
        }
    )
    assert style.colours.background == "1E1E1E"
