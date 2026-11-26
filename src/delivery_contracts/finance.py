"""Contract and finance records: contract, rate card, budgets, Planned Value, contingency.

All amounts are in the single currency of the ``Contract``; no record carries its own currency.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Self

from pydantic import StringConstraints, model_validator

from delivery_contracts.base import (
    ContractModel,
    Hours,
    NonNegativeMoney,
    PositiveMoney,
    SourceId,
    Text,
    Week,
)

CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
"""An ISO 4217 currency code such as ``EUR``."""


class Contract(ContractModel):
    """The fixed-price contract of the Program."""

    contract_id: SourceId
    program_id: SourceId
    contract_value: PositiveMoney
    currency: CurrencyCode
    planned_margin: NonNegativeMoney
    signed_on: date

    @model_validator(mode="after")
    def _check_margin_within_value(self) -> Self:
        """The planned margin cannot exceed the contract value."""
        if self.planned_margin > self.contract_value:
            msg = "planned margin must not exceed the contract value"
            raise ValueError(msg)
        return self


class RateCardEntry(ContractModel):
    """Hourly bill and cost rate for a role, in the contract's currency.

    Cost of a Work Item in a week = its logged hours in that week x the hourly cost rate of
    the Work Item's ``owner_role``, taken from that role's entry with the latest
    ``effective_from`` on or before the week. Story 1.4 computes it; this record only holds rates.
    """

    role: Text
    hourly_bill_rate: NonNegativeMoney
    hourly_cost_rate: NonNegativeMoney
    effective_from: date


class WorkstreamBudget(ContractModel):
    """Budget of one Workstream, in money and hours."""

    workstream_id: SourceId
    budget: NonNegativeMoney
    budget_hours: Hours


class PlannedValueEntry(ContractModel):
    """Planned Value of one Work Item for one week: the time-phased cost baseline (FR-4)."""

    work_item_id: SourceId
    week: Week
    planned_value: NonNegativeMoney


class ContingencyReserve(ContractModel):
    """The Program's contingency reserve."""

    program_id: SourceId
    amount: NonNegativeMoney


class ContingencyDrawdown(ContractModel):
    """A draw on the contingency reserve, optionally linked to what caused it.

    An unlinked drawdown is a valid record; a code check flags it (FR-15).
    """

    drawdown_id: SourceId
    week: Week
    amount: PositiveMoney
    reason: Text
    work_item_id: SourceId | None = None
    risk_id: SourceId | None = None
    dependency_id: SourceId | None = None


class MilestonePayment(ContractModel):
    """A contract payment due on a Milestone."""

    milestone_id: SourceId
    amount: NonNegativeMoney
    due_date: date


class ApprovedChangeRequest(ContractModel):
    """A Change Request the client has approved."""

    change_request_id: SourceId
    title: Text
    approved_on: date
    value: NonNegativeMoney
    added_hours: Hours
