"""Numeric tokens in client text and their comparison with facts (FR-42, G-7, G-8).

FR-42 counts as a number every integer, decimal, percentage, currency amount and duration in
the text a client reads. :func:`numeric_tokens` finds them, each with its kind, its unsigned
value (a multiplier ``k``, ``m``, ``bn``, ``thousand``, ``million`` or ``billion`` applied)
and the precision it was written to. What is not a number is removed first: fact tokens (code
puts the value there), bracketed placeholders, record IDs (``MS-03``), dates (``12 Dec 2026``,
``2026-12-03``, ``week 12``), times and bare years; a digit glued to a letter (``Q4``,
``L3``) is part of a name, not a number.

:func:`equal_to_rounding` compares a token with a fact only like with like
(:func:`same_kind`): money with money facts of the same currency, percent with percent
facts, weeks and hours with their facts, and a plain number by how it was written: with a
multiplier it is an amount (money facts), with decimals a ratio (CPI is a ratio), else a
count. The fact's shown value is rounded to the token's written precision; signs are ignored
(prose says "down 3%").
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
from delivery_copilot.domain.steerco_deck_values import BRACKETED


class TokenKind(StrEnum):
    """What a numeric token measures, as written."""

    MONEY = "money"
    PERCENT = "percent"
    WEEKS = "weeks"
    HOURS = "hours"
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
"""Written multipliers, by their lowercase spelling."""
SYMBOLS: Final[dict[str, str]] = {"€": "EUR", "$": "USD", "£": "GBP"}
"""Currency symbols and the ISO code each stands for."""
YEARS: Final = (Decimal(1900), Decimal(2099))
"""A bare four-digit whole number in this range is a year, not a quantity."""
_ONE: Final = Decimal(1)
_CODES: Final = r"EUR|USD|GBP|CHF"
_MONTH: Final = (
    r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?"
    r"|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
)
_ORDINAL: Final = r"(?:st|nd|rd|th)?"
_DATE: Final = re.compile(
    rf"\b\d{{4}}-\d{{1,2}}-\d{{1,2}}\b"
    rf"|\b\d{{1,2}}[/.]\d{{1,2}}[/.]\d{{2,4}}\b"
    rf"|\b\d{{1,2}}{_ORDINAL}\s+(?:of\s+)?{_MONTH}\b\.?(?:,?\s+\d{{4}}\b)?"
    rf"|\b{_MONTH}\b\.?\s+\d{{1,2}}{_ORDINAL}\b(?:,?\s+\d{{4}}\b)?"
    rf"|\b{_MONTH}\b\.?\s+\d{{4}}\b"
    rf"|\b(?:weeks?|wk|sprints?)\s+\d+(?:\s*(?:-|\N{{EN DASH}}|to|and)\s*\d{{1,2}}\b)?\b"
    rf"|\b\d{{1,2}}:\d{{2}}\b",
    re.IGNORECASE,
)
"""A date, a week or sprint reference, or a time: checked as a Citation, not a number."""
_NUMBER: Final = re.compile(
    rf"(?:(?P<code>\b(?:{_CODES}))\s?|(?P<symbol>[€$£])\s?|(?<![\w.,]))"
    r"(?P<number>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?:\s?(?P<multiplier>bn|mn|[kKmMB]|thousand|million|billion)\b)?"
    r"(?:\s?(?P<percent>%|percent\b|per\s+cent\b|pp\b|percentage\s+points?\b))?"
    rf"(?:\s?(?P<symbol_after>[€$£])|\s(?P<code_after>{_CODES})\b)?"
    r"(?:\s?(?P<duration>weeks?|hours?|hrs?|h)\b)?"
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


def _without_non_numbers(text: str) -> str:
    for pattern in (FACT_TOKEN, BRACKETED, _DATE, RECORD_ID):
        text = pattern.sub(" ", text)
    return text


def _kind(match: re.Match[str], currency: str | None) -> TokenKind:
    duration = match.group("duration")
    if match.group("percent"):
        return TokenKind.PERCENT
    if currency is not None:
        return TokenKind.MONEY
    if duration:
        return TokenKind.WEEKS if duration.lower().startswith("w") else TokenKind.HOURS
    return TokenKind.PLAIN


def _token(match: re.Match[str]) -> NumericToken | None:
    written = match.group("number")
    symbol = match.group("symbol") or match.group("symbol_after")
    currency = match.group("code") or match.group("code_after") or SYMBOLS.get(symbol or "")
    spelled = match.group("multiplier")
    multiplier = MULTIPLIERS[spelled.lower()] if spelled else _ONE
    kind = _kind(match, currency)
    decimals = len(written.partition(".")[2])
    value = Decimal(written.replace(",", "")) * multiplier
    is_year = written.isdigit() and len(written) == len("2026") and YEARS[0] <= value <= YEARS[1]
    if kind is TokenKind.PLAIN and is_year and multiplier == _ONE:
        return None
    return NumericToken(
        text=match.group(0).strip(),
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
