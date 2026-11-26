"""Shared field rules: frozen models, forbidden extras, IDs, money, hours, weeks."""

from __future__ import annotations

from decimal import Decimal

import pytest
from pydantic import ValidationError

from delivery_contracts.base import (
    ContractModel,
    ExactDecimal,
    Hours,
    Money,
    NonNegativeMoney,
    PositiveMoney,
    SourceId,
    Text,
    UniqueIds,
    Week,
    WeekCount,
)


class _Sample(ContractModel):
    sample_id: SourceId
    amount: Money
    hours: Hours
    week: Week


def _sample(**overrides: object) -> dict[str, object]:
    return {"sample_id": "INT-402", "amount": "1000.50", "hours": "7.5", "week": 1} | overrides


def test_valid_sample_parses_with_decimal_money_and_hours() -> None:
    sample = _Sample.model_validate(_sample())
    assert sample.amount == Decimal("1000.50")
    assert isinstance(sample.amount, Decimal)
    assert sample.hours == Decimal("7.5")


def test_source_id_is_kept_exactly() -> None:
    assert _Sample.model_validate(_sample()).sample_id == "INT-402"


@pytest.mark.parametrize("bad_id", ["", " INT-402", "INT-402 ", "INT 402", 402])
def test_source_id_rejects_empty_whitespace_and_non_strings(bad_id: object) -> None:
    with pytest.raises(ValidationError):
        _Sample.model_validate(_sample(sample_id=bad_id))


def test_models_are_frozen() -> None:
    sample = _Sample.model_validate(_sample())
    with pytest.raises(ValidationError):
        sample.week = 2  # type: ignore[misc]  # mutation is the behaviour under test


def test_extra_fields_are_forbidden() -> None:
    with pytest.raises(ValidationError):
        _Sample.model_validate(_sample(unexpected="x"))


@pytest.mark.parametrize("bad_amount", [1000.5, True, "NaN", "Infinity", "-Infinity", "lots"])
def test_money_rejects_float_bool_and_non_finite(bad_amount: object) -> None:
    with pytest.raises(ValidationError):
        _Sample.model_validate(_sample(amount=bad_amount))


@pytest.mark.parametrize("good_amount", [1000, "-250.00", Decimal("0.01")])
def test_money_accepts_int_string_and_decimal(good_amount: object) -> None:
    assert _Sample.model_validate(_sample(amount=good_amount)).amount == Decimal(str(good_amount))


@pytest.mark.parametrize("bad_hours", [-4, "-0.5", "NaN", "lots", 4.5, True])
def test_hours_must_be_finite_and_non_negative(bad_hours: object) -> None:
    with pytest.raises(ValidationError):
        _Sample.model_validate(_sample(hours=bad_hours))


def test_zero_hours_are_valid() -> None:
    assert _Sample.model_validate(_sample(hours=0)).hours == Decimal(0)


@pytest.mark.parametrize("bad_week", [0, -1, "first", True, 2.0])
def test_week_is_an_integer_from_one(bad_week: object) -> None:
    with pytest.raises(ValidationError):
        _Sample.model_validate(_sample(week=bad_week))


class _Extra(ContractModel):
    label: Text
    ids: UniqueIds = ()
    count: WeekCount = 1
    positive: NonNegativeMoney = Decimal(0)
    ratio: ExactDecimal = Decimal(0)


@pytest.mark.parametrize("bad_text", ["", "   ", "\t\n"])
def test_text_needs_a_non_whitespace_character(bad_text: str) -> None:
    with pytest.raises(ValidationError):
        _Extra(label=bad_text)


def test_text_keeps_surrounding_spaces() -> None:
    assert _Extra(label=" Integration Developer ").label == " Integration Developer "


def test_unique_ids_keep_order_and_reject_duplicates() -> None:
    assert _Extra.model_validate({"label": "x", "ids": ["B-2", "A-1"]}).ids == ("B-2", "A-1")
    with pytest.raises(ValidationError, match="unique"):
        _Extra.model_validate({"label": "x", "ids": ["A-1", "A-1"]})
    with pytest.raises(ValidationError):
        _Extra.model_validate({"label": "x", "ids": ["A 1"]})


@pytest.mark.parametrize("bad_count", [0, True, 3.0])
def test_week_count_is_a_strict_integer_from_one(bad_count: object) -> None:
    with pytest.raises(ValidationError):
        _Extra.model_validate({"label": "x", "count": bad_count})


def test_week_count_accepts_ten() -> None:
    assert _Extra.model_validate({"label": "x", "count": 10}).count == 10


@pytest.mark.parametrize("bad_amount", ["-0.01", -1, 1.5, False])
def test_non_negative_money_rejects_negative_float_and_bool(bad_amount: object) -> None:
    with pytest.raises(ValidationError):
        _Extra.model_validate({"label": "x", "positive": bad_amount})


def test_non_negative_money_accepts_zero() -> None:
    assert _Extra.model_validate({"label": "x", "positive": "0"}).positive == Decimal(0)


@pytest.mark.parametrize("bad_ratio", [0.5, True, "NaN"])
def test_exact_decimal_rejects_float_bool_and_non_finite(bad_ratio: object) -> None:
    with pytest.raises(ValidationError):
        _Extra.model_validate({"label": "x", "ratio": bad_ratio})


class _Positive(ContractModel):
    amount: PositiveMoney


@pytest.mark.parametrize("bad_amount", ["0", "-1", 1.5, True])
def test_positive_money_must_be_above_zero(bad_amount: object) -> None:
    with pytest.raises(ValidationError):
        _Positive.model_validate({"amount": bad_amount})


def test_positive_money_accepts_one_cent() -> None:
    assert _Positive.model_validate({"amount": "0.01"}).amount == Decimal("0.01")
