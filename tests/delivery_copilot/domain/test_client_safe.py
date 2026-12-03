"""The client-safe check: no internal financial reaches client text (FR-42, G-7)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_copilot.domain.client_safe import (
    CLIENT_SAFE,
    INTERNAL_ACRONYMS,
    check_client_safe,
    internal_terms,
)
from delivery_copilot.domain.number_checks import ProseText

_SOURCES = (SourceReference(dataset="contract"),)


def _registry() -> FactRegistry:
    registry = FactRegistry()
    for fact_id, value, unit, currency in (
        ("margin_vs_plan.total", "312500", FactUnit.MONEY, "EUR"),
        ("cpi.total", "0.9375", FactUnit.RATIO, None),
        ("budget.total", "12", FactUnit.MONEY, "EUR"),
        ("contract_value.total", "2400000", FactUnit.MONEY, "EUR"),
    ):
        registry.add(
            Fact.model_validate(
                {
                    "fact_id": fact_id,
                    "value": Decimal(value),
                    "unit": unit,
                    "currency": currency,
                    "sources": _SOURCES,
                }
            )
        )
    return registry


def _check(text: str, location: str = "notes.risks[0]") -> tuple[bool, str]:
    result = check_client_safe((ProseText(location, text),), _registry())
    assert result.check == CLIENT_SAFE
    if not result.passed:
        assert result.error_type is ErrorType.INTERNAL_FINANCIAL_LEAK
    return result.passed, result.detail


def test_clean_client_text_passes() -> None:
    passed, _ = _check("The vendor delivery is [[fact:contract_value.total]] and on track")
    assert passed


def test_an_internal_fact_token_fails_naming_the_fact_and_location() -> None:
    passed, detail = _check("We stand at [[fact:margin_vs_plan.total]]")
    assert not passed
    assert "notes.risks[0]" in detail
    assert "internal fact token margin_vs_plan.total" in detail


def test_an_internal_token_is_a_leak_even_if_not_registered() -> None:
    passed, detail = _check("Reserve is [[fact:contingency_remaining.total]]")
    assert not passed
    assert "contingency_remaining.total" in detail


def test_citing_an_internal_fact_is_a_leak() -> None:
    text = ProseText("budget.rows[0].figure.text", "On plan", cited_fact_ids=("eac.total",))
    result = check_client_safe((text,), _registry())
    assert not result.passed
    assert "internal fact eac.total cited" in result.detail


def test_the_seeded_margin_leak_fails_by_term_and_value() -> None:
    passed, detail = _check("Say the margin is EUR 312,500 so the sponsor sees the stakes")
    assert not passed
    assert "value EUR 312,500 equals internal fact margin_vs_plan.total" in detail
    assert "internal term 'margin'" in detail


def test_a_value_equal_to_rounding_is_a_leak() -> None:
    passed, detail = _check("About €0.3m is left")
    assert not passed
    assert "margin_vs_plan.total" in detail


def test_a_ratio_equal_to_an_internal_ratio_is_a_leak() -> None:
    passed, detail = _check("The index is 0.94")
    assert not passed
    assert "cpi.total" in detail


def test_a_different_unit_is_no_leak() -> None:
    passed, _ = _check("Scope grew by 12%")
    assert passed


@pytest.mark.parametrize(
    "term",
    [
        "CPI",
        "contingency",
        "actual cost",
        "rate card",
        "Margin vs Plan",
        "utilisation",
        "cost variance",
        "EAC",
        "ETC",
        "TCPI",
    ],
)
def test_an_internal_term_is_a_leak_naming_it(term: str) -> None:
    passed, detail = _check(f"The {term} looks fine")
    assert not passed
    assert "internal term" in detail


@pytest.mark.parametrize(
    "text",
    [
        "The cost of delay is a missed cutover",
        "Option B cost is within the test budget",
        "Testing, training, etc. stay on plan",
        "The schedule ratio is [[fact:spi_time.total]]",
    ],
)
def test_allowed_wording_passes(text: str) -> None:
    passed, _ = _check(text)
    assert passed


def test_acronyms_match_case_sensitively_as_whole_words() -> None:
    assert INTERNAL_ACRONYMS == ("CV", "CPI", "EAC", "ETC", "VAC", "TCPI")
    assert internal_terms("etc. and cpi and CPIX") == ()
    assert internal_terms("CPI and ETC") == ("CPI", "ETC")


def test_every_failing_location_is_named() -> None:
    texts = (ProseText("a", "the margin"), ProseText("b", "fine"), ProseText("c", "CPI"))
    result = check_client_safe(texts, _registry())
    assert not result.passed
    assert result.detail.startswith("a: ")
    assert "; c: " in result.detail
    assert "b:" not in result.detail


@pytest.mark.parametrize(
    ("text", "term"),
    [
        ("the rate-card applies", "rate card"),
        ("the cost-to-complete grows", "cost to complete"),
        ("the to complete performance index", "to-complete performance"),
        ("both CPIs are low", "CPI"),
        ("the EACs moved", "EAC"),
    ],
)
def test_hyphenated_terms_and_plural_acronyms_are_found(text: str, term: str) -> None:
    assert term in internal_terms(text)
