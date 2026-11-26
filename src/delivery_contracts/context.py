"""Program context data: Milestones, Assumptions, Dependencies, Master Data, SKUs, UAT.

Each record is a per-week snapshot: a Milestone's forecast date, a Dependency's status, a
Master Data table's readiness and a SKU's cleansing status are the state at the end of the
snapshot's week. ``Assumption.status_by_week`` is the exception and keeps the full history up
to that week, because spotting an Assumption that flipped from Open to Invalidated needs the
earlier weeks, which a reader of one snapshot would otherwise not have.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Self

from pydantic import Field, model_validator

from delivery_contracts.base import (
    ContractModel,
    ExactDecimal,
    NonNegativeMoney,
    SourceId,
    Text,
    UniqueIds,
    Week,
)

PERCENT_MAX = 100
"""Upper bound of a percentage."""


class Milestone(ContractModel):
    """A contractual Milestone with baseline and forecast dates."""

    milestone_id: SourceId
    name: Text
    baseline_date: date
    forecast_date: date
    penalty: NonNegativeMoney | None = None
    bonus: NonNegativeMoney | None = None


class AssumptionStatus(StrEnum):
    """Status of an Assumption in a given week."""

    OPEN = "Open"
    VALIDATED = "Validated"
    INVALIDATED = "Invalidated"


class AssumptionWeekStatus(ContractModel):
    """The status an Assumption had in one week."""

    week: Week
    status: AssumptionStatus


class Assumption(ContractModel):
    """A planning Assumption the Program depends on, with its status per week."""

    assumption_id: SourceId
    description: Text
    owner_role: Text
    status_by_week: Annotated[tuple[AssumptionWeekStatus, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _check_one_status_per_week_in_order(self) -> Self:
        """Weeks are strictly increasing, so each week has one status and the last is latest."""
        weeks = [entry.week for entry in self.status_by_week]
        if any(later <= earlier for earlier, later in pairwise(weeks)):
            msg = "status_by_week must list each week once, in increasing order"
            raise ValueError(msg)
        return self


class DependencyProviderType(StrEnum):
    """Who provides what a Dependency needs."""

    WORKSTREAM = "Workstream"
    CLIENT = "Client"
    THIRD_PARTY = "Third party"


class DependencyStatus(StrEnum):
    """Status of a Dependency."""

    OPEN = "Open"
    BLOCKED = "Blocked"
    RESOLVED = "Resolved"


class Dependency(ContractModel):
    """Something the Program needs from a provider by a date."""

    dependency_id: SourceId
    description: Text
    owner_role: Text
    provider_type: DependencyProviderType
    needed_by: date
    status: DependencyStatus
    work_item_ids: UniqueIds
    milestone_id: SourceId | None = None


class ReadinessStatus(StrEnum):
    """Readiness of a Master Data table for migration."""

    NOT_STARTED = "Not started"
    IN_PROGRESS = "In progress"
    READY = "Ready"


class MasterDataTable(ContractModel):
    """A Master Data table, such as the Item Master, with its readiness."""

    table_id: SourceId
    name: Text
    owner_role: Text
    critical: Annotated[bool, Field(strict=True)]
    readiness_pct: Annotated[ExactDecimal, Field(ge=0, le=PERCENT_MAX)]
    readiness_status: ReadinessStatus


class CleansingStatus(StrEnum):
    """Data cleansing progress of a SKU."""

    NOT_STARTED = "Not Started"
    IN_PROGRESS = "In Progress"
    CLEANSED = "Cleansed"


class Sku(ContractModel):
    """A SKU in a Master Data table."""

    sku_id: SourceId
    table_id: SourceId
    description: Text
    cleansing_status: CleansingStatus


class UatScenario(ContractModel):
    """A UAT scenario and the SKUs that block it."""

    scenario_id: SourceId
    title: Text
    blocking_sku_ids: UniqueIds
    primary_blocking_sku_id: SourceId | None = None

    @model_validator(mode="after")
    def _check_primary_is_blocking(self) -> Self:
        """The primary blocking SKU, when given, is one of the blocking SKUs."""
        primary = self.primary_blocking_sku_id
        if primary is not None and primary not in self.blocking_sku_ids:
            msg = "primary blocking SKU must be one of the blocking SKUs"
            raise ValueError(msg)
        return self
