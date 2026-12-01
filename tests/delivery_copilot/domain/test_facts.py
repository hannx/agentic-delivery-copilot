"""Resolving a fact: the one place a fact's value is rounded and formatted (AD-5, G-8)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.facts import (
    Fact,
    FactAudience,
    FactRegistry,
    FactRegistryError,
    FactUnit,
    SourceReference,
)
from delivery_copilot.domain.facts import ResolvedFact, format_change, format_value, resolve_fact

SOURCE = SourceReference(dataset="contract", record_ids=("CTR-001",))


def _registry(*facts: tuple[str, str, FactUnit]) -> FactRegistry:
    registry = FactRegistry()
    for identifier, value, unit in facts:
        registry.add(
            Fact.model_validate(
                {
                    "fact_id": identifier,
                    "value": Decimal(value),
                    "unit": unit,
                    "currency": "EUR" if unit is FactUnit.MONEY else None,
                    "sources": (SOURCE,),
                }
            )
        )
    return registry


@pytest.mark.parametrize(
    ("value", "rounded", "text"),
    [
        ("-182234.695", "-182234.70", "EUR -182,234.70"),
        ("1234.004", "1234.00", "EUR 1,234.00"),
        ("0.005", "0.01", "EUR 0.01"),
        ("-0.005", "-0.01", "EUR -0.01"),
        ("0", "0.00", "EUR 0.00"),
        ("-0.001", "0.00", "EUR 0.00"),
    ],
)
def test_money_is_rounded_half_up_to_cents_with_its_currency(
    value: str, rounded: str, text: str
) -> None:
    resolved = resolve_fact(
        _registry(("margin_vs_plan.program", value, FactUnit.MONEY)), "margin_vs_plan.program"
    )
    assert resolved.value == Decimal(rounded)
    assert resolved.text == text


@pytest.mark.parametrize(
    ("unit", "value", "rounded", "text"),
    [
        (FactUnit.RATIO, "1.15235", "1.1524", "1.1524"),
        (FactUnit.PERCENT, "1.13285", "113.3", "113.3%"),
        (FactUnit.HOURS, "764.85", "764.9", "764.9 h"),
        (FactUnit.WEEKS, "2.48515", "2.4852", "2.4852 weeks"),
        (FactUnit.COUNT, "5", "5", "5"),
    ],
)
def test_other_units_are_rounded_once_and_labelled(
    unit: FactUnit, value: str, rounded: str, text: str
) -> None:
    resolved = resolve_fact(_registry(("cpi.program", value, unit)), "cpi.program")
    assert resolved.value == Decimal(rounded)
    assert resolved.text == text


def test_the_registry_keeps_the_unrounded_value() -> None:
    registry = _registry(("eac.program", "916785.4049", FactUnit.MONEY))
    resolve_fact(registry, "eac.program")
    assert registry.get("eac.program").value == Decimal("916785.4049")


def test_a_resolved_fact_carries_its_identity_and_provenance() -> None:
    registry = _registry(("contract_value.program", "1000", FactUnit.MONEY))
    resolved = resolve_fact(registry, "contract_value.program")
    assert resolved == ResolvedFact(
        fact_id="contract_value.program",
        value=Decimal("1000.00"),
        text="EUR 1,000.00",
        unit=FactUnit.MONEY,
        audience=FactAudience.CLIENT_SAFE,
        sources=(SOURCE,),
        derived_from=(),
    )
    assert resolved.anchor == "fact-contract_value.program"


def test_a_resolved_fact_links_the_facts_it_derives_from() -> None:
    registry = _registry(("budget.program", "1", FactUnit.MONEY))
    registry.add(
        Fact.model_validate(
            {
                "fact_id": "eac.program",
                "value": Decimal(2),
                "unit": FactUnit.MONEY,
                "currency": "EUR",
                "derived_from": ("budget.program",),
            }
        )
    )
    resolved = resolve_fact(registry, "eac.program")
    assert resolved.derived_links == (("budget.program", "fact-budget.program"),)


def test_resolving_an_unknown_fact_fails() -> None:
    with pytest.raises(FactRegistryError, match=r"eac\.program"):
        resolve_fact(FactRegistry(), "eac.program")


@pytest.mark.parametrize(
    ("value", "unit", "currency", "expected"),
    [
        ("1234.565", FactUnit.MONEY, "EUR", "EUR 1,234.57"),
        ("0.12345", FactUnit.PERCENT, None, "12.3%"),
        ("0.123456", FactUnit.RATIO, None, "0.1235"),
        ("1.00005", FactUnit.WEEKS, None, "1.0001 weeks"),
        ("2.25", FactUnit.HOURS, None, "2.3 h"),
        ("-0.001", FactUnit.MONEY, "EUR", "EUR 0.00"),
        ("40", FactUnit.COUNT, None, "40"),
    ],
)
def test_format_value_rounds_once_like_resolve_fact(
    value: str, unit: FactUnit, currency: str | None, expected: str
) -> None:
    assert format_value(Decimal(value), unit, currency).text == expected


@pytest.mark.parametrize(
    ("change", "unit", "currency", "expected"),
    [
        ("-149.9999", FactUnit.MONEY, "EUR", "EUR -150.00"),
        ("1234.5", FactUnit.MONEY, "EUR", "EUR +1,234.50"),
        ("0.004", FactUnit.MONEY, "EUR", "EUR 0.00"),
        ("0.025", FactUnit.PERCENT, None, "+2.5 pp"),
        ("-0.0004", FactUnit.PERCENT, None, "0.0 pp"),
        ("-0.12345", FactUnit.RATIO, None, "-0.1235"),
        ("0.5", FactUnit.WEEKS, None, "+0.5000 weeks"),
        ("1", FactUnit.HOURS, None, "+1.0 h"),
        ("0", FactUnit.RATIO, None, "0.0000"),
        ("-3", FactUnit.COUNT, None, "-3"),
    ],
)
def test_format_change_is_signed_and_percent_is_in_percentage_points(
    change: str, unit: FactUnit, currency: str | None, expected: str
) -> None:
    assert format_change(Decimal(change), unit, currency) == expected
