"""Resolving facts for display: the only place a fact's value is rounded and formatted.

The Fact Registry holds unrounded ``Decimal`` values. Every renderer (the Run Report now,
the SteerCo Pack later) shows a fact through :func:`resolve_fact`, so a figure is rounded
once, the same way everywhere (G-8): money half up to 0.01, ratios and weeks to 0.0001,
percentages (held as ratios, shown times 100) and hours to 0.1, counts as whole numbers.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from delivery_contracts.facts import FactAudience, FactRegistry, FactUnit, SourceReference

QUANTUM: Final[dict[FactUnit, Decimal]] = {
    FactUnit.MONEY: Decimal("0.01"),
    FactUnit.RATIO: Decimal("0.0001"),
    FactUnit.PERCENT: Decimal("0.1"),
    FactUnit.HOURS: Decimal("0.1"),
    FactUnit.WEEKS: Decimal("0.0001"),
    FactUnit.COUNT: Decimal(1),
}
"""How finely each unit is shown; the answer key rounds money and ratios the same way."""

HUNDRED: Final = Decimal(100)
"""A percent fact holds a ratio (0.15) and is shown times 100 (15.0%)."""

ANCHOR_PREFIX: Final = "fact-"
"""Page anchor of a fact's source list: ``fact-<fact ID>``."""


@dataclass(frozen=True)
class ResolvedFact:
    """A fact ready to show: its rounded value, its display text and where it came from."""

    fact_id: str
    value: Decimal
    text: str
    unit: FactUnit
    audience: FactAudience
    sources: tuple[SourceReference, ...]
    derived_from: tuple[str, ...]

    @property
    def anchor(self) -> str:
        """The page anchor of this fact's source list."""
        return fact_anchor(self.fact_id)

    @property
    def derived_links(self) -> tuple[tuple[str, str], ...]:
        """Each fact this one was derived from, with its page anchor."""
        return tuple((name, fact_anchor(name)) for name in self.derived_from)


def fact_anchor(fact_id: str) -> str:
    """Return the page anchor of a fact's source list: ``fact-<fact ID>``."""
    return f"{ANCHOR_PREFIX}{fact_id}"


@dataclass(frozen=True)
class ShownValue:
    """A value rounded for display and its text."""

    value: Decimal
    text: str


def _text(value: Decimal, unit: FactUnit, currency: str | None) -> str:
    if unit is FactUnit.MONEY:
        return f"{currency} {value:,.2f}"
    if unit is FactUnit.PERCENT:
        return f"{value}%"
    if unit is FactUnit.HOURS:
        return f"{value} h"
    if unit is FactUnit.WEEKS:
        return f"{value} weeks"
    return str(value)


def _rounded(value: Decimal, unit: FactUnit) -> Decimal:
    shown = value * HUNDRED if unit is FactUnit.PERCENT else value
    rounded = shown.quantize(QUANTUM[unit], rounding=ROUND_HALF_UP)
    return rounded if rounded else abs(rounded)  # a value that rounds to zero has no minus sign


def format_value(value: Decimal, unit: FactUnit, currency: str | None) -> ShownValue:
    """Round an unrounded fact value half up for its unit and format it for display."""
    rounded = _rounded(value, unit)
    return ShownValue(value=rounded, text=_text(rounded, unit, currency))


def format_change(change: Decimal, unit: FactUnit, currency: str | None) -> str:
    """Format the change of a figure between two weeks, signed; percent in percentage points.

    The change is rounded like the figure itself; a change that rounds to zero has no sign.
    """
    rounded = _rounded(change, unit)
    sign = "+" if rounded > 0 else "-" if rounded < 0 else ""
    size = abs(rounded)
    if unit is FactUnit.PERCENT:
        return f"{sign}{size} pp"
    if unit is FactUnit.MONEY:
        return f"{currency} {sign}{size:,.2f}"
    return f"{sign}{_text(size, unit, currency)}"


def resolve_fact(registry: FactRegistry, fact_id: str) -> ResolvedFact:
    """Return the fact ``fact_id`` of ``registry``, rounded half up and formatted.

    Raises:
        FactRegistryError: If no such fact is registered.
    """
    fact = registry.get(fact_id)
    shown = format_value(fact.value, fact.unit, fact.currency)
    return ResolvedFact(
        fact_id=fact.fact_id,
        value=shown.value,
        text=shown.text,
        unit=fact.unit,
        audience=fact.audience,
        sources=fact.sources,
        derived_from=fact.derived_from,
    )
