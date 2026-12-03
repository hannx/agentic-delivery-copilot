"""Numeric tokens in client text and their comparison with facts (FR-42, G-7, G-8).

FR-42 counts as a number every integer, decimal, percentage, currency amount and duration in
the text a client reads. :func:`numeric_tokens` finds them, each with its kind, its unsigned
value (a multiplier ``k``, ``bn``, ``thousand``, ``million`` or ``billion`` applied, any
case; a single ``m`` or ``b`` only next to a currency) and the precision it was written to.
Thousands may be grouped with commas or spaces (``EUR 312 500``). What is not a number is
removed first: fact tokens (code puts the value there), bracketed placeholders with no digit
in them, record IDs (``MS-03``; ``EUR-312,500`` is an amount), dates (``12 Dec 2026``,
``2026-12-03``, ``week 12``), times and bare years; a digit glued to a letter (``Q4``,
``L3``) is part of a name, not a number.

:func:`equal_to_rounding` compares a token with a fact only like with like
(:func:`same_kind`): money with money facts of the same currency, percent with percent
facts, weeks and hours with their facts, and a plain number by how it was written: with a
multiplier it is an amount (money facts), with decimals a ratio (CPI is a ratio), else a
count. Days and months match no fact. The fact's shown value is rounded to the token's
written precision; signs are ignored (prose says "down 3%").
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Final

from delivery_contracts.facts import Fact, FactUnit
from delivery_copilot.domain.facts import format_value
from delivery_copilot.domain.number_checks import FACT_TOKEN, RECORD_ID


class TokenKind(StrEnum):
    """What a numeric token measures, as written."""

    MONEY = "money"
    PERCENT = "percent"
    WEEKS = "weeks"
    HOURS = "hours"
    DAYS = "days"
    MONTHS = "months"
    PLAIN = "plain"


MULTIPLIERS: Final[dict[str, Decimal]] = {
    "k": Decimal(1000),
    "thousand": Decimal(1000),
    "m": Decimal(1000000),
    "mn": Decimal(1000000),
    "million": Decimal(1000000),
    "bn": Decimal(1000000000),
    "b": Decimal(1000000000),
    "billion": Decimal(1000000000),
}
"""Written multipliers, by their lowercase spelling, matched ignoring case."""
CURRENCY_ONLY_MULTIPLIERS: Final = frozenset({"m", "b"})
"""Single letters read as a multiplier only next to a currency ("Phase 2 B" is no amount)."""
CURRENCY_CODES: Final = ("EUR", "USD", "GBP", "CHF")
"""Currency codes, matched ignoring case; a record ID starting with one is an amount."""
SYMBOLS: Final[dict[str, str]] = {"€": "EUR", "$": "USD", "£": "GBP"}
"""Currency symbols and the ISO code each stands for."""
YEARS: Final = (Decimal(1900), Decimal(2099))
"""A bare four-digit whole number in this range is a year, not a quantity."""
_ONE: Final = Decimal(1)
_CODES: Final = rf"(?i:{'|'.join(CURRENCY_CODES)})"
_MONTH_NOT_MAY: Final = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_MONTH: Final = rf"(?:may|{_MONTH_NOT_MAY})"
_ORDINAL: Final = r"(?:st|nd|rd|th)?"
_DATE: Final = re.compile(
    rf"\b\d{{4}}-\d{{1,2}}-\d{{1,2}}\b"
    rf"|\b\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{2,4}}\b"
    rf"|\b\d{{1,2}}{_ORDINAL}\s+(?:of\s+)?{_MONTH_NOT_MAY}\b\.?(?:,?\s+\d{{4}}\b)?"
    rf"|\b\d{{1,2}}{_ORDINAL}\s+(?:of\s+)?may\b,?\s+\d{{4}}\b"
    rf"|\b{_MONTH}\b\.?\s+\d{{1,2}}{_ORDINAL}\b(?:,?\s+\d{{4}}\b)?"
    rf"|\b{_MONTH}\b\.?\s+\d{{4}}\b"
    rf"|\b(?:weeks?|wk|sprints?)\s+\d+(?:\s*(?:-|\N{{EN DASH}}|to|and)\s*\d{{1,2}}\b)?\b"
    rf"|\b\d{{1,2}}:\d{{2}}\b",
    re.IGNORECASE,
)
"""A date, a week or sprint reference, or a time: checked as a Citation, not a number.
"<day> may" is a date only with a year after it, so "3 of the 5 may slip" keeps its numbers."""
_SPACES: Final = " \N{NO-BREAK SPACE}\N{NARROW NO-BREAK SPACE}"
"""Thousands separators besides the comma: space, no-break space, narrow no-break space."""
_PLACEHOLDER: Final = re.compile(r"\[[^\[\]\d]+\]")
"""A bracketed placeholder with no digit in it; ``[EUR 312,500]`` is a figure, not one."""
_NUMBER: Final = re.compile(
    rf"(?:(?P<code>\b{_CODES})[\s-]?|(?P<symbol>[€$£])\s?|(?<![\w.,]))"
    rf"(?P<number>(?:\d{{1,3}}(?:,\d{{3}}(?!\d))+|\d{{1,3}}(?:[{_SPACES}]\d{{3}}(?!\d))+|\d+)"
    r"(?:\.\d+)?)"
    r"(?:\s?(?P<multiplier>(?i:bn|mn|thousand|million|billion|k|m|b))\b)?"
    r"(?:\s?(?P<percent>%|percent\b|per\s+cent\b|pp\b|percentage\s+points?\b))?"
    rf"(?:\s?(?P<symbol_after>[€$£])|\s(?P<code_after>{_CODES})\b)?"
    r"(?:\s?(?P<duration>weeks?|hours?|hrs?|h|days?|months?)\b)?"
)
"""A number with its optional currency, multiplier, percent sign and duration unit."""


@dataclass(frozen=True)
class NumericToken:
    """A number as written in client text.

    Attributes:
        text: The token as written, e.g. ``€0.3m``; only digits, units and currency.
        kind: What it measures, as written.
        value: Its unsigned value, multiplier applied (``€0.3m`` is 300000).
        decimals: Digits written after the decimal point.
        multiplier: The written multiplier's factor; 1 without one.
        currency: The ISO code of a money token; None for other kinds.
    """

    text: str
    kind: TokenKind
    value: Decimal
    decimals: int
    multiplier: Decimal = _ONE
    currency: str | None = None

    @property
    def quantum(self) -> Decimal:
        """The precision it was written to, multiplier applied (``€0.3m``: 100000)."""
        return _ONE.scaleb(-self.decimals) * self.multiplier


def _id_or_amount(match: re.Match[str]) -> str:
    """Blank a record ID, but keep an amount shaped like one (``EUR-312,500``)."""
    is_amount = match.group(0).split("-", 1)[0].upper() in CURRENCY_CODES
    return match.group(0) if is_amount else " "


def _without_non_numbers(text: str) -> str:
    for pattern in (FACT_TOKEN, _PLACEHOLDER, _DATE):
        text = pattern.sub(" ", text)
    return RECORD_ID.sub(_id_or_amount, text)


_DURATIONS: Final = (
    ("w", TokenKind.WEEKS),
    ("d", TokenKind.DAYS),
    ("m", TokenKind.MONTHS),
    ("h", TokenKind.HOURS),
)


def _kind(match: re.Match[str], currency: str | None) -> TokenKind:
    duration = match.group("duration")
    if match.group("percent"):
        return TokenKind.PERCENT
    if currency is not None:
        return TokenKind.MONEY
    if duration:
        first = duration[0].lower()
        return next(kind for letter, kind in _DURATIONS if letter == first)
    return TokenKind.PLAIN


def _token(match: re.Match[str]) -> NumericToken | None:
    written = match.group("number")
    symbol = match.group("symbol") or match.group("symbol_after")
    code = match.group("code") or match.group("code_after")
    currency = code.upper() if code else SYMBOLS.get(symbol or "")
    spelled = (match.group("multiplier") or "").lower()
    text = match.group(0).strip()
    if spelled in CURRENCY_ONLY_MULTIPLIERS and currency is None:
        spelled, text = "", match.string[match.start() : match.end("number")].strip()
    multiplier = MULTIPLIERS[spelled] if spelled else _ONE
    kind = _kind(match, currency)
    decimals = len(written.partition(".")[2])
    digits = "".join(character for character in written if character.isdigit() or character == ".")
    value = Decimal(digits) * multiplier
    is_year = written.isdigit() and len(written) == len("2026") and YEARS[0] <= value <= YEARS[1]
    if kind is TokenKind.PLAIN and is_year and multiplier == _ONE:
        return None
    return NumericToken(
        text=text,
        kind=kind,
        value=value,
        decimals=decimals,
        multiplier=multiplier,
        currency=currency if kind is TokenKind.MONEY else None,
    )


def numeric_tokens(text: str) -> tuple[NumericToken, ...]:
    """Return every numeric token of ``text`` in order; dates, IDs and fact tokens excluded."""
    found = (_token(match) for match in _NUMBER.finditer(_without_non_numbers(text)))
    return tuple(token for token in found if token is not None)


def _plain_unit(token: NumericToken) -> FactUnit:
    if token.multiplier != _ONE:
        return FactUnit.MONEY
    return FactUnit.RATIO if token.decimals else FactUnit.COUNT


_UNITS: Final[dict[TokenKind, FactUnit]] = {
    TokenKind.MONEY: FactUnit.MONEY,
    TokenKind.PERCENT: FactUnit.PERCENT,
    TokenKind.WEEKS: FactUnit.WEEKS,
    TokenKind.HOURS: FactUnit.HOURS,
}


def same_kind(token: NumericToken, fact: Fact) -> bool:
    """Whether ``token`` and ``fact`` measure the same thing, so their values can be compared.

    Money compares with money facts of the same currency (a plain amount with a multiplier
    with any money fact), percent with percent, weeks and hours with their facts, a plain
    decimal with ratio facts and a plain whole number with count facts.
    """
    if token.kind in {TokenKind.DAYS, TokenKind.MONTHS}:
        return False  # no fact is measured in days or months
    unit = _UNITS.get(token.kind) or _plain_unit(token)
    if unit is not fact.unit:
        return False
    return token.kind is not TokenKind.MONEY or token.currency == fact.currency


def shown_value(fact: Fact) -> Decimal:
    """The fact's value as shown (rounded for its unit, percent times 100), unsigned."""
    return abs(format_value(fact.value, fact.unit, fact.currency).value)


def equal_to_rounding(token: NumericToken, fact: Fact) -> bool:
    """Whether ``token`` is ``fact``'s shown value rounded to the token's written precision.

    Only a token and fact of the same kind (:func:`same_kind`) can be equal; signs are ignored.
    """
    if not same_kind(token, fact):
        return False
    quantum = token.quantum
    rounded = (shown_value(fact) / quantum).quantize(_ONE, rounding=ROUND_HALF_UP) * quantum
    return rounded == token.value
