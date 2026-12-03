"""The SteerCo Pack style: brand, fonts and colour scheme, set per client before rendering.

The defaults are the owner-approved classic consulting standard (docs/pack-visual-standard.md).
A DM replaces any part of it with a style file (``config/pack-styles/*.toml``), for example to
follow a client's style guide. Colours are validated at the boundary, including WCAG contrast,
so a client palette cannot make slides unreadable. Sizes and layout stay fixed: they are the
fit budget the slide builder relies on.
"""

from __future__ import annotations

from typing import Annotated, Final, Self

from pydantic import BeforeValidator, StringConstraints, model_validator

from delivery_contracts.base import ContractModel

BODY_CONTRAST: Final = 4.5
"""WCAG AA for normal text: body text, and text on the cover."""
LARGE_CONTRAST: Final = 3.0
"""WCAG AA for large or bold text: titles, section labels, grey labels and footer."""
_SRGB_THRESHOLD: Final = 0.03928
_SRGB_DIVISOR: Final = 12.92
_GAMMA_OFFSET: Final = 0.055
_GAMMA_SCALE: Final = 1.055
_GAMMA: Final = 2.4
_LUMINANCE_WEIGHTS: Final = (0.2126, 0.7152, 0.0722)
_FLARE: Final = 0.05


def _normalise_hex(value: object) -> object:
    return value.strip().lstrip("#").upper() if isinstance(value, str) else value


HexColour = Annotated[
    str,
    BeforeValidator(_normalise_hex),
    StringConstraints(pattern=r"^[0-9A-F]{6}$"),
]
"""A colour as six hex digits, e.g. ``1F5AA6`` (``#1f5aa6`` is accepted and normalised)."""

FontName = Annotated[
    str, StringConstraints(pattern=r"^[^\x00-\x1f]*\S[^\x00-\x1f]*$", max_length=64)
]
"""A font family name as Office shows it, e.g. ``Georgia``; one line, at most 64 characters."""


def _channel(value: int) -> float:
    srgb = value / 255
    if srgb <= _SRGB_THRESHOLD:
        return srgb / _SRGB_DIVISOR
    return float(((srgb + _GAMMA_OFFSET) / _GAMMA_SCALE) ** _GAMMA)


def _luminance(colour: str) -> float:
    channels = (int(colour[i : i + 2], 16) for i in (0, 2, 4))
    return sum(w * _channel(c) for w, c in zip(_LUMINANCE_WEIGHTS, channels, strict=True))


def contrast_ratio(foreground: str, background: str) -> float:
    """WCAG 2 contrast ratio of two six-digit hex colours, from 1 to 21."""
    light, dark = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (light + _FLARE) / (dark + _FLARE)


class PackFonts(ContractModel):
    """Font families: titles and body text. Pick fonts installed where the deck is opened."""

    title: FontName = "Georgia"
    body: FontName = "Arial"


class PackColours(ContractModel):
    """The colour scheme; each name says where the colour is used."""

    primary: HexColour = "0B2545"
    """Slide titles, the rule under them, and the cover background."""
    accent: HexColour = "1F5AA6"
    """Section labels, bullets, key-message numbers, the recommended option, the ask bar."""
    accent_light: HexColour = "8DA9C4"
    """Brand and subtitle on the cover."""
    text: HexColour = "262626"
    """Body text."""
    muted: HexColour = "7F7F7F"
    """Labels, table headers, footer, Citations."""
    rule: HexColour = "D9D9D9"
    """Thin rules between items."""
    table_header: HexColour = "F2F2F2"
    """Table header fill."""
    background: HexColour = "FFFFFF"
    """Content slide background and table body fill."""
    cover_text: HexColour = "FFFFFF"
    """Program name and date on the cover."""

    @model_validator(mode="after")
    def _check_contrast(self) -> Self:
        """Refuse colours too close to their background to read (WCAG AA)."""
        pairs = (
            ("text", self.text, "background", self.background, BODY_CONTRAST),
            ("primary", self.primary, "background", self.background, LARGE_CONTRAST),
            ("muted", self.muted, "background", self.background, LARGE_CONTRAST),
            ("accent", self.accent, "background", self.background, LARGE_CONTRAST),
            ("muted", self.muted, "table_header", self.table_header, LARGE_CONTRAST),
            ("cover_text", self.cover_text, "primary", self.primary, BODY_CONTRAST),
            ("accent_light", self.accent_light, "primary", self.primary, LARGE_CONTRAST),
        )
        for name, colour, on_name, on, minimum in pairs:
            ratio = contrast_ratio(colour, on)
            if ratio < minimum:
                msg = (
                    f"colours.{name} #{colour} on {on_name} #{on} has contrast "
                    f"{ratio:.1f}:1, below {minimum}:1: pick a darker or lighter colour"
                )
                raise ValueError(msg)
        return self


class RagColours(ContractModel):
    """RAG dot colours; the word is always shown too, so colour is never the only signal."""

    green: HexColour = "2E7D4F"
    amber: HexColour = "E0A100"
    red: HexColour = "C0392B"
    cannot_assess: HexColour = "A6A6A6"


class PackStyle(ContractModel):
    """How the SteerCo Pack looks: brand on the cover, fonts and colours."""

    brand: Annotated[str, StringConstraints(max_length=60)] = "Northwind Advisory"
    """Firm name on the cover; empty for none. Fictional in this repository."""
    fonts: PackFonts = PackFonts()
    colours: PackColours = PackColours()
    rag: RagColours = RagColours()
