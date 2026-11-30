"""Program config: the one schema for a Program's settings (NFR-3, AD-11).

A Program config holds the Workstreams, the source, the thresholds, the risk matrix bands, the
Earned Value crediting rule and the model per agent role. It is loaded from
``config/programs/<program_id>.toml``; unknown keys are refused at every level. Secrets never
live here: they come from the environment (NFR-6).
"""

from __future__ import annotations

import math
from decimal import Decimal
from itertools import pairwise
from typing import Annotated, Final, Literal

from pydantic import (
    AfterValidator,
    BeforeValidator,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from delivery_contracts.base import ContractModel, SourceId, Text
from delivery_contracts.model_roles import ModelRoles
from delivery_contracts.source import WEEK_OPERATIONS, SourceOperation

SIMPLE_NAME_PATTERN: Final = r"^[A-Za-z0-9][A-Za-z0-9_-]*$"
"""A name safe to use as one folder name: letters, digits, ``-`` and ``_``, no dot first."""

SimpleName = Annotated[str, StringConstraints(pattern=SIMPLE_NAME_PATTERN)]
"""A Program ID or run ID: usable as a single path segment, never as a path."""

MODULE_PATTERN: Final = r"^[A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z_][A-Za-z0-9_]*)*$"
"""A dotted Python module name, as given to ``python -m``."""

RISK_SCALE: Final = range(1, 6)
"""Likelihood and impact are each scored 1 to 5."""

ACHIEVABLE_RISK_SCORES: Final = frozenset(
    likelihood * impact for likelihood in RISK_SCALE for impact in RISK_SCALE
)
"""Every Risk Score that a likelihood times an impact can produce."""

MAX_RISK_SCORE: Final = max(RISK_SCALE) ** 2

DEFAULT_WORKSTREAM_OVERSPEND: Final = Decimal("0.15")
DEFAULT_ALERT_BURN_RATIO: Final = Decimal("1.5")
DEFAULT_SCHEDULE_SLIP_WEEKS: Final = Decimal(1)
DEFAULT_SOURCE_TIMEOUT_SECONDS: Final = 30.0
MAX_SOURCE_TIMEOUT_SECONDS: Final = 600.0


def _config_decimal(value: object) -> object:
    """Accept TOML ints, floats and strings as Decimals; refuse bools.

    A float is converted through its shortest ``str`` form, so ``0.15`` becomes exactly
    ``Decimal("0.15")`` rather than the binary float's long expansion.
    """
    _reject_bool(value)
    if isinstance(value, float):
        if not math.isfinite(value):
            msg = "must be a finite number"
            raise ValueError(msg)
        return Decimal(str(value))
    return value


def _reject_bool(value: object) -> object:
    """Refuse a bool where TOML would otherwise read ``true`` as the number 1."""
    if isinstance(value, bool):
        msg = "must be a number, not a bool"
        raise ValueError(msg)
    return value


ConfigDecimal = Annotated[
    Decimal, BeforeValidator(_config_decimal), Field(allow_inf_nan=False, gt=0)
]
"""A positive, finite threshold given as a TOML int, float or string; never a bool."""


class WorkstreamConfig(ContractModel):
    """A Workstream of the Program, as the DM names it."""

    workstream_id: SourceId
    name: Text


def _unique_week_operations(
    operations: tuple[SourceOperation, ...],
) -> tuple[SourceOperation, ...]:
    """Refuse operations that are not week operations, and any operation named twice."""
    not_week = [operation.value for operation in operations if operation not in WEEK_OPERATIONS]
    if not_week:
        msg = f"only week operations can be disabled, not {', '.join(not_week)}"
        raise ValueError(msg)
    if len(set(operations)) != len(operations):
        msg = "each operation may be disabled only once"
        raise ValueError(msg)
    return operations


class SourceConfig(ContractModel):
    """A read-only MCP source started over stdio as ``python -m <module> <args>``.

    ``disabled_operations`` names week operations that are not called; each becomes a data
    gap in the run, never an error (NFR-4).
    """

    kind: Literal["mcp_stdio"] = "mcp_stdio"
    module: Annotated[str, StringConstraints(pattern=MODULE_PATTERN)]
    args: tuple[SourceId, ...] = ()
    timeout_seconds: Annotated[
        float, BeforeValidator(_reject_bool), Field(gt=0, le=MAX_SOURCE_TIMEOUT_SECONDS)
    ] = DEFAULT_SOURCE_TIMEOUT_SECONDS
    disabled_operations: Annotated[
        tuple[SourceOperation, ...], AfterValidator(_unique_week_operations)
    ] = ()


class Thresholds(ContractModel):
    """Thresholds of the finance and schedule Signals (PRD defaults)."""

    workstream_overspend: Annotated[ConfigDecimal, Field(le=1)] = DEFAULT_WORKSTREAM_OVERSPEND
    """Share over budget at which a Workstream counts as overspent (0.15 = 15%), at most 1."""
    alert_burn_ratio: Annotated[ConfigDecimal, Field(ge=1)] = DEFAULT_ALERT_BURN_RATIO
    """Burn at or above this multiple of the Work Item's Estimate raises an Alert (FR-29)."""
    schedule_slip_weeks: ConfigDecimal = DEFAULT_SCHEDULE_SLIP_WEEKS
    """Weeks behind schedule (SV(t), Earned Schedule) at which a Workstream raises a Signal."""


RiskScore = Annotated[int, Field(strict=True, ge=1, le=MAX_RISK_SCORE)]


class RiskBand(ContractModel):
    """A named range of Risk Scores, both ends included."""

    level: Text
    min_score: RiskScore
    max_score: RiskScore

    @model_validator(mode="after")
    def _ordered(self) -> RiskBand:
        if self.min_score > self.max_score:
            msg = "min_score must not exceed max_score"
            raise ValueError(msg)
        return self


class RiskMatrix(ContractModel):
    """Risk Score bands, and the lowest level for a Risk with any score of 5."""

    bands: Annotated[tuple[RiskBand, ...], Field(min_length=1)]
    any_five_minimum_level: Text
    """A Risk with likelihood or impact 5 is at least this level."""

    @field_validator("bands")
    @classmethod
    def _bands_partition_the_scores(cls, bands: tuple[RiskBand, ...]) -> tuple[RiskBand, ...]:
        levels = [band.level for band in bands]
        if len(set(levels)) != len(levels):
            msg = "band levels must be unique"
            raise ValueError(msg)
        for previous, band in pairwise(bands):
            if band.min_score <= previous.max_score:
                msg = "bands must be in ascending order and must not overlap"
                raise ValueError(msg)
        uncovered = sorted(
            score
            for score in ACHIEVABLE_RISK_SCORES
            if not any(band.min_score <= score <= band.max_score for band in bands)
        )
        if uncovered:
            msg = f"Risk Scores {uncovered} fall in no band"
            raise ValueError(msg)
        return bands

    @model_validator(mode="after")
    def _any_five_level_is_a_band(self) -> RiskMatrix:
        if self.any_five_minimum_level not in {band.level for band in self.bands}:
            msg = "any_five_minimum_level must be one of the band levels"
            raise ValueError(msg)
        return self


CreditingRule = Literal["0/100", "50/50"]
"""How Earned Value credits a Work Item: ``0/100`` on completion, or ``50/50`` (half once
started, the rest when Done)."""


class EarnedValue(ContractModel):
    """How Earned Value credits a Work Item: ``0/100`` on completion, or ``50/50``."""

    crediting_rule: CreditingRule = "0/100"


class ProgramConfig(ContractModel):
    """Every setting of one Program; one file per Program (AD-11)."""

    program_id: SimpleName
    workstreams: Annotated[tuple[WorkstreamConfig, ...], Field(min_length=1)]
    sources: Annotated[tuple[SourceConfig, ...], Field(min_length=1, max_length=1)]
    """Phase 1 reads exactly one source."""
    thresholds: Thresholds = Thresholds()
    risk_matrix: RiskMatrix
    earned_value: EarnedValue = EarnedValue()
    model_roles: ModelRoles

    @field_validator("workstreams")
    @classmethod
    def _unique_workstreams(
        cls, workstreams: tuple[WorkstreamConfig, ...]
    ) -> tuple[WorkstreamConfig, ...]:
        ids = [workstream.workstream_id for workstream in workstreams]
        if len(set(ids)) != len(ids):
            msg = "Workstream IDs must be unique"
            raise ValueError(msg)
        return workstreams

    @property
    def source(self) -> SourceConfig:
        """The Program's one source."""
        return self.sources[0]
