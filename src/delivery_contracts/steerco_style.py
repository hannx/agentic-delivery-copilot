"""The SteerCo Pack style: brand, fonts and colour scheme, set per client before rendering.

The default is the owner-approved classic consulting look (docs/steerco-visual-standard.md).
A DM replaces any part of it with a style file (``config/steerco-styles/*.toml``), for example
to follow a client's style guide. Text colours are checked at the boundary against WCAG AA
contrast; layout and sizes stay fixed in the template.
"""

from __future__ import annotations

import math
from typing import Annotated, Final, Self

from pydantic import BeforeValidator, StringConstraints, model_validator

from delivery_contracts.base import ContractModel

TEXT_CONTRAST: Final = 4.5
"""WCAG AA for normal-size text. Every pair checked carries text below WCAG's large size
(18 pt, or 14 pt bold) somewhere: footer and Citations at 9 pt, chip labels at 10 pt bold,
table text at 12 pt."""
BODY_CHECKED_FONTS: Final = frozenset(
    {"arial", "helvetica", "liberation sans", "arimo", "calibri", "carlito"}
)
"""Body fonts the boxes and tables were checked with (rendered sample read slide by slide):
Arial and fonts metric-compatible with it or narrower."""
TITLE_CHECKED_FONTS: Final = BODY_CHECKED_FONTS | frozenset(
    {"georgia", "cambria", "times new roman", "liberation serif"}
)
"""Title fonts checked: the body fonts, plus Georgia and serif fonts no wider than it."""
_SRGB_THRESHOLD: Final = 0.03928
_SRGB_DIVISOR: Final = 12.92
_GAMMA_OFFSET: Final = 0.055
_GAMMA_SCALE: Final = 1.055
_GAMMA: Final = 2.4
_LUMINANCE_WEIGHTS: Final = (0.2126, 0.7152, 0.0722)
_FLARE: Final = 0.05
_HUNDREDTHS: Final = 100


def _normalise_hex(value: object) -> object:
    return value.strip().removeprefix("#").upper() if isinstance(value, str) else value


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


HexColour = Annotated[
    str,
    BeforeValidator(_normalise_hex),
    StringConstraints(pattern=r"^[0-9A-F]{6}$"),
]
"""A colour as six hex digits, e.g. ``0B2545`` (``#0b2545`` is accepted and normalised)."""

_WRITABLE = r"[^\x00-\x1f\x7f\ufffe\uffff]"
"""A character that can be written to the deck's XML on one line."""
_VISIBLE = r"[^\s\x00-\x1f\x7f\ufffe\uffff]"

FontName = Annotated[
    str, StringConstraints(pattern=rf"^{_WRITABLE}*{_VISIBLE}{_WRITABLE}*$", max_length=64)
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


type _Pair = tuple[str, str, str, str]
"""Name and colour of the text, then name and colour of what it sits on."""


def _problems(pairs: tuple[_Pair, ...]) -> list[str]:
    """One line for each pair below WCAG AA, its ratio rounded down to two decimals."""
    problems = []
    for name, colour, on_name, on in pairs:
        ratio = contrast_ratio(colour, on)
        if ratio < TEXT_CONTRAST:
            shown = math.floor(ratio * _HUNDREDTHS) / _HUNDREDTHS
            problems.append(
                f"{name} #{colour} on {on_name} #{on} has contrast "
                f"{shown:.2f}:1, below {TEXT_CONTRAST}:1"
            )
    return problems


def _refuse(problems: list[str]) -> None:
    if problems:
        msg = "; ".join(problems) + ": pick a darker or lighter colour"
        raise ValueError(msg)


_Line = Annotated[
    str,
    BeforeValidator(_strip),
    StringConstraints(pattern=rf"^{_WRITABLE}*$", max_length=60),
]
"""A short one-line name, at most 60 characters; blank becomes empty."""


class SteercoFonts(ContractModel):
    """Font families: slide titles, and everything else. Pick fonts installed where it opens."""

    title: FontName = "Georgia"
    body: FontName = "Arial"


class SteercoColours(ContractModel):
    """The colour scheme; each name says where the colour is used."""

    title: HexColour = "0B2545"
    """Slide titles and the cover title."""
    primary: HexColour = "0B2545"
    """Cover bar, wordmark, table header fill, divider background."""
    on_primary: HexColour = "FFFFFF"
    """Text on the primary colour: table header text, divider titles."""
    text: HexColour = "1B1F24"
    """Body and table text, RAG chip labels."""
    tint: HexColour = "EEF2F8"
    """Alternate table rows, placeholder highlight, the review tag on the cover."""
    muted: HexColour = "5A6472"
    """Footer, Citations, review notes."""
    rule: HexColour = "D1D5DB"
    """Rule under titles, table lines, box borders."""
    background: HexColour = "FFFFFF"
    """Slide background and plain table rows."""
    warning: HexColour = "A84800"
    """The ``[Unverified]`` marker."""

    @model_validator(mode="after")
    def _check_contrast(self) -> Self:
        """Refuse text colours too close to what they sit on (WCAG AA), naming each one."""
        on_background = ("background", self.background)
        on_tint = ("tint", self.tint)
        pairs: tuple[_Pair, ...] = (
            ("colours.text", self.text, *on_background),
            ("colours.text", self.text, *on_tint),
            ("colours.title", self.title, *on_background),
            ("colours.title", self.title, *on_tint),
            ("colours.primary", self.primary, *on_background),
            ("colours.on_primary", self.on_primary, "primary", self.primary),
            ("colours.muted", self.muted, *on_background),
            ("colours.muted", self.muted, *on_tint),
            ("colours.warning", self.warning, *on_background),
            ("colours.warning", self.warning, *on_tint),
        )
        _refuse(_problems(pairs))
        return self


class SteercoRagColours(ContractModel):
    """RAG chip fills; the RAG word is always written on the chip too."""

    red: HexColour = "E06A1A"
    amber: HexColour = "E69F00"
    green: HexColour = "009E73"


class SteercoStyle(ContractModel):
    """How the SteerCo Pack looks: brand on the cover, fonts and colours."""

    brand: _Line = "Quillmere Partners"
    """Your firm's name: the deck file's author and theme name; empty for a neutral name.
    Fictional in this repository."""
    wordmark: _Line = "QUILLMERE"
    """The name on the cover, top left (upper-cased); empty for none."""
    fonts: SteercoFonts = SteercoFonts()
    colours: SteercoColours = SteercoColours()
    rag: SteercoRagColours = SteercoRagColours()

    @model_validator(mode="after")
    def _check_chip_labels(self) -> Self:
        """Refuse RAG fills on which the chip's word, in the text colour, is hard to read."""
        text = self.colours.text
        pairs: tuple[_Pair, ...] = tuple(
            ("colours.text", text, f"rag.{name}", fill)
            for name, fill in (
                ("red", self.rag.red),
                ("amber", self.rag.amber),
                ("green", self.rag.green),
            )
        )
        _refuse(_problems(pairs))
        return self

    def untested_fonts(self) -> tuple[str, ...]:
        """The style's fonts the layout was not checked with in their role, title font first."""
        checks = (
            (self.fonts.title, TITLE_CHECKED_FONTS),
            (self.fonts.body, BODY_CHECKED_FONTS),
        )
        failing = (name for name, checked in checks if name.casefold() not in checked)
        return tuple(dict.fromkeys(failing))
