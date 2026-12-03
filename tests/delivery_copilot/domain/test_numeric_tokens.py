"""Numeric tokens in client text: kind, value, written precision; dates and IDs excluded (FR-42)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.facts import Fact, FactUnit, SourceReference
from delivery_copilot.domain.numeric_tokens import (
    NumericToken,
    TokenKind,
    equal_to_rounding,
    numeric_tokens,
    same_kind,
)

_SOURCES = (SourceReference(dataset="contract"),)


def _fact(fact_id: str, value: str, unit: FactUnit, currency: str | None = None) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": fact_id,
            "value": Decimal(value),
            "unit": unit,
            "currency": currency,
            "sources": _SOURCES,
        }
    )


MARGIN = _fact("margin_vs_plan.total", "-312500", FactUnit.MONEY, "EUR")
CONTRACT = _fact("contract_value.total", "2400000", FactUnit.MONEY, "EUR")
CPI = _fact("cpi.total", "0.9375", FactUnit.RATIO)
BURN = _fact("burn_vs_plan.total", "0.1234", FactUnit.PERCENT)
SLIP = _fact("schedule_variance_time.ms_03", "1.5", FactUnit.WEEKS)
HOURS = _fact("workstream_logged_hours.ws_int", "120", FactUnit.HOURS)
COUNT = _fact("sku_count.total", "12", FactUnit.COUNT)


def _one(text: str) -> NumericToken:
    tokens = numeric_tokens(text)
    assert len(tokens) == 1, tokens
    return tokens[0]


# --- finding tokens ---


def test_a_currency_amount_with_a_code_is_money() -> None:
    token = _one("the margin is EUR 312,500 this week")
    assert token == NumericToken(
        text="EUR 312,500",
        kind=TokenKind.MONEY,
        value=Decimal(312500),
        decimals=0,
        multiplier=Decimal(1),
        currency="EUR",
    )


def test_a_symbol_and_a_multiplier_give_the_value_and_the_written_precision() -> None:
    token = _one("about €0.3m left")
    assert token.kind is TokenKind.MONEY
    assert token.currency == "EUR"
    assert token.value == Decimal(300000)
    assert token.quantum == Decimal(100000)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("2.6 million", Decimal(2600000)),
        ("312k", Decimal(312000)),
        ("1.2bn", Decimal(1200000000)),
        ("4 thousand", Decimal(4000)),
    ],
)
def test_a_plain_number_with_a_multiplier(text: str, value: Decimal) -> None:
    token = _one(text)
    assert token.kind is TokenKind.PLAIN
    assert token.value == value
    assert token.currency is None


@pytest.mark.parametrize("text", ["12%", "12 %", "12 percent", "12 per cent", "12 pp"])
def test_percentages_and_points(text: str) -> None:
    token = _one(f"burn is {text} over")
    assert token.kind is TokenKind.PERCENT
    assert token.value == Decimal(12)


def test_a_code_after_the_amount_and_a_dollar_sign() -> None:
    assert _one("312,500 EUR").currency == "EUR"
    assert _one("$5").currency == "USD"
    assert _one("£5").currency == "GBP"


def test_durations_are_numbers_of_their_unit() -> None:
    assert _one("slipped 1.5 weeks").kind is TokenKind.WEEKS
    assert _one("logged 120 hours").kind is TokenKind.HOURS
    assert _one("logged 120h").kind is TokenKind.HOURS


def test_a_sign_is_ignored() -> None:
    assert _one("down -3%").value == Decimal(3)
    assert _one("down \N{MINUS SIGN}3%").value == Decimal(3)


def test_plain_numbers_and_ratios() -> None:
    assert _one("CPI 0.94 today").decimals == 2
    token = _one("two decisions, 2 options")
    assert (token.kind, token.value, token.decimals) == (TokenKind.PLAIN, Decimal(2), 0)


@pytest.mark.parametrize(
    "text",
    [
        "decide by 12 Dec 2026",
        "decide by 12 December",
        "as of 2026-12-03",
        "as of 03/12/2026",
        "on Dec 12, 2026",
        "from Dec 2026",
        "in week 12",
        "in weeks 12-13",
        "in sprint 4",
        "at 09:00",
        "MS-03 slipped",
        "SIG-004-001 and TR-07-3-U06",
        "in Q4",
        "rated L3 and I2",
        "go-live in 2027",
        "Priced as a CR: [€__]",
        "the [[fact:contract_value.total]] holds",
        "no digits at all",
    ],
)
def test_dates_ids_placeholders_and_fact_tokens_are_not_numbers(text: str) -> None:
    assert numeric_tokens(text) == ()


def test_several_tokens_in_order() -> None:
    tokens = numeric_tokens("EUR 2,400,000 and 12% and 1.5 weeks")
    assert [t.kind for t in tokens] == [TokenKind.MONEY, TokenKind.PERCENT, TokenKind.WEEKS]


# --- comparing with facts ---


def test_like_is_compared_only_with_like() -> None:
    assert same_kind(_one("EUR 5"), MARGIN)
    assert not same_kind(_one("USD 5"), MARGIN)
    assert not same_kind(_one("12%"), _fact("budget.total", "12", FactUnit.MONEY, "EUR"))
    assert same_kind(_one("12%"), BURN)
    assert same_kind(_one("0.94"), CPI)
    assert not same_kind(_one("1"), CPI)
    assert same_kind(_one("12"), COUNT)
    assert same_kind(_one("2.6 million"), CONTRACT)
    assert same_kind(_one("1.5 weeks"), SLIP)
    assert same_kind(_one("120 h"), HOURS)
    assert not same_kind(_one("1.5 weeks"), CPI)


@pytest.mark.parametrize(
    ("text", "fact", "equal"),
    [
        ("EUR 312,500", MARGIN, True),
        ("€0.3m", MARGIN, True),  # 0.3125 m rounds to 0.3 m
        ("€0.31m", MARGIN, True),
        ("€0.32m", MARGIN, False),
        ("EUR 312,000", MARGIN, False),
        ("0.94", CPI, True),
        ("0.9", CPI, True),
        ("0.93", CPI, False),
        ("12%", BURN, True),  # 12.3% shown
        ("12.3%", BURN, True),
        ("12.4%", BURN, False),
        ("EUR 2,400,000", CONTRACT, True),
        ("2.4 million", CONTRACT, True),
        ("2.6 million", CONTRACT, False),
        ("12%", _fact("budget.total", "12", FactUnit.MONEY, "EUR"), False),
    ],
)
def test_equal_to_rounding(text: str, fact: Fact, *, equal: bool) -> None:
    assert equal_to_rounding(_one(text), fact) is equal


# --- review fixes ---


def test_a_bracketed_figure_is_a_number_not_a_placeholder() -> None:
    token = _one("the margin [EUR 312,500]")
    assert (token.kind, token.value) == (TokenKind.MONEY, Decimal(312500))
    assert numeric_tokens("[€__] and [Owner]") == ()


@pytest.mark.parametrize(("text", "count"), [("0.92 may fall", 1), ("3 of the 5 may slip", 2)])
def test_may_after_a_number_is_a_verb_unless_a_year_follows(text: str, count: int) -> None:
    assert len(numeric_tokens(text)) == count
    assert numeric_tokens("on 12 May 2026") == ()


def test_an_amount_shaped_like_a_record_id_is_an_amount() -> None:
    token = _one("EUR-312,500")
    assert (token.currency, token.value) == ("EUR", Decimal(312500))
    assert numeric_tokens("MS-03 and CR-007") == ()


@pytest.mark.parametrize(
    "text", ["EUR 312 500", "EUR 312\N{NO-BREAK SPACE}500", "EUR 312\N{NARROW NO-BREAK SPACE}500"]
)
def test_space_grouped_thousands_are_one_number(text: str) -> None:
    assert _one(text).value == Decimal(312500)


def test_three_of_five_stays_two_numbers() -> None:
    assert [t.value for t in numeric_tokens("3 of the 5 and 12 345 678")] == [
        Decimal(3),
        Decimal(5),
        Decimal(12345678),
    ]


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("2.6 Million", Decimal(2600000)),
        ("1.2 Bn", Decimal(1200000000)),
        ("312K", Decimal(312000)),
        ("eur 5", Decimal(5)),
        ("EUR 1.2b", Decimal(1200000000)),
        ("€2M", Decimal(2000000)),
    ],
)
def test_multipliers_and_codes_ignore_case(text: str, value: Decimal) -> None:
    assert _one(text).value == value


def test_a_lowercase_code_is_money_in_upper_case() -> None:
    assert _one("eur 5").currency == "EUR"


@pytest.mark.parametrize("text", ["Phase 2 B", "Option 2 b", "2 m away"])
def test_a_single_letter_m_or_b_without_a_currency_is_no_multiplier(text: str) -> None:
    token = _one(text)
    assert (token.value, token.multiplier, token.text) == (Decimal(2), Decimal(1), "2")


@pytest.mark.parametrize(
    ("text", "kind"), [("10 days", TokenKind.DAYS), ("3 months", TokenKind.MONTHS)]
)
def test_days_and_months_match_no_fact(text: str, kind: TokenKind) -> None:
    token = _one(text)
    assert token.kind is kind
    assert not same_kind(token, _fact("sku_count.total", str(token.value), FactUnit.COUNT))
