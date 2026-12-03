"""The number check: every typed number traces to a fact, else pack and source value (FR-42)."""

from __future__ import annotations

from decimal import Decimal

from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_copilot.domain.number_checks import ProseText
from delivery_copilot.domain.pack_numbers import (
    NUMBER_CHECK,
    NumberMismatch,
    check_numbers,
    number_mismatches,
)

_SOURCES = (SourceReference(dataset="contract"),)


def _registry() -> FactRegistry:
    registry = FactRegistry()
    for fact_id, value, unit, currency in (
        ("contract_value.total", "2400000", FactUnit.MONEY, "EUR"),
        ("penalty_exposure.total", "120000", FactUnit.MONEY, "EUR"),
        ("margin_vs_plan.total", "2490000", FactUnit.MONEY, "EUR"),
        ("schedule_variance_time.ms_03", "1.5", FactUnit.WEEKS, None),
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


def test_a_typed_number_with_no_fact_fails_with_pack_and_nearest_source_value() -> None:
    text = ProseText("notes.budget[0]", "The contract is worth 2.6 million")
    assert number_mismatches((text,), _registry()) == (
        NumberMismatch(
            location="notes.budget[0]",
            pack_value="2.6 million",
            source_value="EUR 2,400,000.00",
            fact_id="contract_value.total",
        ),
    )
    result = check_numbers((text,), _registry())
    assert result.check == NUMBER_CHECK
    assert result.error_type is ErrorType.NUMBER_MISMATCH
    assert result.detail == (
        "notes.budget[0]: pack value 2.6 million; nearest source value EUR 2,400,000.00"
        " (contract_value.total)"
    )


def test_the_nearest_source_value_is_never_an_internal_fact() -> None:
    # The internal margin (2.49 m) is closer to 2.6 m, but only client-safe facts are shown.
    (mismatch,) = number_mismatches((ProseText("x", "EUR 2.6m"),), _registry())
    assert mismatch.fact_id == "contract_value.total"


def test_a_number_equal_to_a_fact_passes() -> None:
    texts = (
        ProseText("a", "The contract is EUR 2,400,000"),
        ProseText("b", "Exposure is €0.12m and the slip is 1.5 weeks"),
    )
    assert check_numbers(texts, _registry()).passed


def test_with_no_fact_of_that_kind_the_detail_says_so() -> None:
    result = check_numbers((ProseText("t", "Scope grew 12%"),), _registry())
    assert not result.passed
    assert result.detail == "t: pack value 12%; no client-safe fact of that kind"


def test_dates_and_ids_are_not_numbers() -> None:
    text = ProseText("t", "MS-03 moves to 12 Dec 2026, see week 12 and 2026-12-03")
    assert check_numbers((text,), _registry()).passed


def test_every_mismatch_is_listed_in_order() -> None:
    texts = (ProseText("a", "2 options and EUR 5"), ProseText("b", "fine"))
    result = check_numbers(texts, _registry())
    assert result.detail.startswith("a: pack value 2; ")
    assert "; a: pack value EUR 5; nearest source value EUR 120,000.00" in result.detail


def test_a_cited_fact_of_the_same_kind_is_the_source_value() -> None:
    text = ProseText(
        "budget.rows[2].figure.text",
        "EUR 2,350,000",
        cited_fact_ids=(
            "schedule_variance_time.ms_03",
            "margin_vs_plan.total",
            "penalty_exposure.total",
        ),
    )
    (mismatch,) = number_mismatches((text,), _registry())
    # Nearest would be the contract value; the block cites the penalty exposure.
    assert (mismatch.fact_id, mismatch.source_value) == ("penalty_exposure.total", "EUR 120,000.00")


def test_an_unregistered_or_other_kind_citation_falls_back_to_the_nearest() -> None:
    text = ProseText("t", "EUR 2,350,000", cited_fact_ids=("contract_value.other",))
    (mismatch,) = number_mismatches((text,), _registry())
    assert mismatch.fact_id == "contract_value.total"
