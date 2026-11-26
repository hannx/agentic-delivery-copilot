"""Contract and finance records: money is Decimal and floats are rejected."""

from __future__ import annotations

from decimal import Decimal
from typing import Any, get_args

import pytest
from pydantic import ValidationError

from delivery_contracts.base import ContractModel
from delivery_contracts.finance import (
    ApprovedChangeRequest,
    ContingencyDrawdown,
    ContingencyReserve,
    Contract,
    MilestonePayment,
    PlannedValueEntry,
    RateCardEntry,
    WorkstreamBudget,
)

VALID_RECORDS: list[tuple[type[ContractModel], dict[str, Any], str]] = [
    (
        Contract,
        {
            "contract_id": "CTR-01",
            "program_id": "PRG-01",
            "contract_value": "1200000.00",
            "currency": "EUR",
            "planned_margin": "240000.00",
            "signed_on": "2026-02-15",
        },
        "contract_value",
    ),
    (
        RateCardEntry,
        {
            "role": "Integration Developer",
            "hourly_bill_rate": "120.00",
            "hourly_cost_rate": "76.25",
            "effective_from": "2026-03-01",
        },
        "hourly_bill_rate",
    ),
    (
        WorkstreamBudget,
        {"workstream_id": "WS-INT", "budget": "300000.00", "budget_hours": "2400"},
        "budget",
    ),
    (
        PlannedValueEntry,
        {"work_item_id": "INT-402", "week": 2, "planned_value": "3000.00"},
        "planned_value",
    ),
    (ContingencyReserve, {"program_id": "PRG-01", "amount": "60000.00"}, "amount"),
    (
        ContingencyDrawdown,
        {
            "drawdown_id": "CD-01",
            "week": 4,
            "amount": "5000.00",
            "reason": "Extra interface testing",
            "work_item_id": "INT-402",
        },
        "amount",
    ),
    (
        MilestonePayment,
        {"milestone_id": "MS-UAT", "amount": "150000.00", "due_date": "2026-05-08"},
        "amount",
    ),
    (
        ApprovedChangeRequest,
        {
            "change_request_id": "CR-01",
            "title": "Extra pricing report",
            "approved_on": "2026-03-25",
            "value": "18000.00",
            "added_hours": "120",
        },
        "value",
    ),
]


@pytest.mark.parametrize(
    ("model", "record", "money_field"), VALID_RECORDS, ids=[m.__name__ for m, _, _ in VALID_RECORDS]
)
def test_finance_record_parses_money_as_decimal(
    model: type[ContractModel], record: dict[str, Any], money_field: str
) -> None:
    parsed = model.model_validate(record)
    assert isinstance(getattr(parsed, money_field), Decimal)
    assert getattr(parsed, money_field) == Decimal(record[money_field])


@pytest.mark.parametrize(
    ("model", "record", "money_field"), VALID_RECORDS, ids=[m.__name__ for m, _, _ in VALID_RECORDS]
)
def test_finance_record_rejects_float_money(
    model: type[ContractModel], record: dict[str, Any], money_field: str
) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(record | {money_field: 1000.5})


def test_drawdown_links_are_optional() -> None:
    drawdown = ContingencyDrawdown.model_validate(
        {"drawdown_id": "CD-02", "week": 5, "amount": "2000.00", "reason": "Unlinked spend"}
    )
    assert (drawdown.work_item_id, drawdown.risk_id, drawdown.dependency_id) == (None, None, None)


def test_contract_currency_must_be_a_three_letter_code() -> None:
    record = dict(VALID_RECORDS[0][1]) | {"currency": "euro"}
    with pytest.raises(ValidationError):
        Contract.model_validate(record)


MONEY_FIELDS: list[tuple[type[ContractModel], dict[str, Any], str]] = [
    (model, record, field)
    for model, record, _ in VALID_RECORDS
    for field in model.model_fields
    if field
    in {
        "contract_value",
        "planned_margin",
        "hourly_bill_rate",
        "hourly_cost_rate",
        "budget",
        "planned_value",
        "amount",
        "value",
    }
]


@pytest.mark.parametrize(
    ("model", "record", "money_field"),
    MONEY_FIELDS,
    ids=[f"{m.__name__}.{f}" for m, _, f in MONEY_FIELDS],
)
def test_finance_amounts_cannot_be_negative(
    model: type[ContractModel], record: dict[str, Any], money_field: str
) -> None:
    with pytest.raises(ValidationError):
        model.model_validate(record | {money_field: "-0.01"})


def test_every_finance_model_has_its_money_fields_checked() -> None:
    # Money fields are the Decimal fields; hours are Decimal too but named *_hours.
    decimal_fields = {
        (model, name)
        for model, _, _ in VALID_RECORDS
        for name, info in model.model_fields.items()
        if Decimal in (info.annotation, *get_args(info.annotation)) and not name.endswith("hours")
    }
    assert decimal_fields == {(model, field) for model, _, field in MONEY_FIELDS}


def test_contract_value_must_be_positive() -> None:
    record = dict(VALID_RECORDS[0][1]) | {"contract_value": "0", "planned_margin": "0"}
    with pytest.raises(ValidationError):
        Contract.model_validate(record)


def test_planned_margin_may_equal_but_not_exceed_contract_value() -> None:
    record = dict(VALID_RECORDS[0][1])
    equal = Contract.model_validate(record | {"planned_margin": record["contract_value"]})
    assert equal.planned_margin == equal.contract_value
    with pytest.raises(ValidationError, match="planned margin"):
        Contract.model_validate(record | {"planned_margin": "1200000.01"})


def test_contract_has_a_planned_margin_amount() -> None:
    contract = Contract.model_validate(VALID_RECORDS[0][1])
    assert contract.planned_margin == Decimal("240000.00")


def test_rate_card_rates_are_hourly() -> None:
    entry = RateCardEntry.model_validate(VALID_RECORDS[1][1])
    assert (entry.hourly_bill_rate, entry.hourly_cost_rate) == (Decimal(120), Decimal("76.25"))


def test_planned_value_is_per_work_item_and_week() -> None:
    entry = PlannedValueEntry.model_validate(VALID_RECORDS[3][1])
    assert (entry.work_item_id, entry.week) == ("INT-402", 2)
    assert set(PlannedValueEntry.model_fields) == {"work_item_id", "week", "planned_value"}


def test_drawdown_amount_must_be_positive() -> None:
    record = dict(VALID_RECORDS[5][1]) | {"amount": "0"}
    with pytest.raises(ValidationError):
        ContingencyDrawdown.model_validate(record)


@pytest.mark.parametrize("bad_hours", [12.5, True, "-1"])
def test_budget_and_change_request_hours_reject_float_bool_and_negative(bad_hours: object) -> None:
    with pytest.raises(ValidationError):
        WorkstreamBudget.model_validate(dict(VALID_RECORDS[2][1]) | {"budget_hours": bad_hours})
    with pytest.raises(ValidationError):
        ApprovedChangeRequest.model_validate(dict(VALID_RECORDS[7][1]) | {"added_hours": bad_hours})
