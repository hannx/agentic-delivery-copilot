"""Shared field rules for all contract models: IDs, text, money, hours, weeks, base class."""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StringConstraints,
)


class ContractModel(BaseModel):
    """Base for all contract models: immutable, and unknown fields are rejected."""

    model_config = ConfigDict(frozen=True, extra="forbid")


def _reject_float_and_bool(value: object) -> object:
    """Refuse binary floats and bools for Decimal quantities, so no rounding error enters."""
    if isinstance(value, float | bool):
        msg = "must be given as a string, integer or Decimal, never a float or bool"
        raise ValueError(msg)
    return value


def _require_unique(ids: tuple[str, ...]) -> tuple[str, ...]:
    """Refuse an ID list that names the same ID twice."""
    if len(set(ids)) != len(ids):
        msg = "IDs must be unique"
        raise ValueError(msg)
    return ids


SourceId = Annotated[str, StringConstraints(min_length=1, pattern=r"^\S+$")]
"""A source system ID such as ``INT-402``: non-empty, no whitespace, kept exactly as given."""

UniqueIds = Annotated[tuple[SourceId, ...], AfterValidator(_require_unique)]
"""A list of source IDs in the given order, each appearing once."""

Text = Annotated[str, StringConstraints(pattern=r"\S")]
"""Free text with at least one non-whitespace character (names, roles, descriptions)."""

ExactDecimal = Annotated[
    Decimal, BeforeValidator(_reject_float_and_bool), Field(allow_inf_nan=False)
]
"""A finite Decimal quantity; float and bool input is rejected. Base of all Decimal fields."""

Money = ExactDecimal
"""An amount of money: a finite Decimal; float and bool input is rejected."""

NonNegativeMoney = Annotated[Money, Field(ge=0)]
"""An amount of money that cannot be negative."""

PositiveMoney = Annotated[NonNegativeMoney, Field(gt=0)]
"""An amount of money greater than zero."""

Hours = Annotated[ExactDecimal, Field(ge=0)]
"""A number of hours: a finite, non-negative Decimal; float and bool input is rejected."""

Week = Annotated[int, Field(strict=True, ge=1)]
"""A Program week number, counted from 1; bool, float and string input is rejected."""

WeekCount = Annotated[int, Field(strict=True, ge=1)]
"""A number of weeks, at least 1; bool, float and string input is rejected."""
