"""Work Items with their weekly logged hours and status history."""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from itertools import pairwise
from typing import Annotated, Self

from pydantic import AwareDatetime, Field, model_validator

from delivery_contracts.base import ContractModel, Hours, SourceId, Text, UniqueIds, Week


class WorkItemType(StrEnum):
    """Kind of Work Item."""

    FEATURE = "Feature"
    STORY = "Story"
    TASK = "Task"
    BUG = "Bug"


class WorkItemSeverity(StrEnum):
    """Severity of a Work Item; only some types (bugs) carry one."""

    LOW = "Low"
    MEDIUM = "Medium"
    HIGH = "High"
    CRITICAL = "Critical"


class WorkItemStatus(StrEnum):
    """Workflow status of a Work Item."""

    TO_DO = "To Do"
    IN_PROGRESS = "In Progress"
    BLOCKED = "Blocked"
    IN_REVIEW = "In Review"
    DONE = "Done"
    REOPENED = "Reopened"


class WeeklyHours(ContractModel):
    """Hours one person logged on a Work Item in one week."""

    week: Week
    person_id: SourceId
    hours: Hours


class StatusChange(ContractModel):
    """One entry in a Work Item's status history."""

    status: WorkItemStatus
    changed_at: AwareDatetime


class WorkItem(ContractModel):
    """A Work Item as read from the source.

    Business defects (duplicates, missing Estimate, due date already past at creation,
    hours after close, hours on the wrong Work Item) are valid here; code checks find them.
    Baseline and current dates have no ordering rule for the same reason.
    """

    work_item_id: SourceId
    workstream_id: SourceId
    title: Text
    type: WorkItemType
    severity: WorkItemSeverity | None = None
    owner_role: Text
    owner_id: SourceId
    estimate_hours: Hours | None = None
    logged_hours: tuple[WeeklyHours, ...]
    status_history: Annotated[tuple[StatusChange, ...], Field(min_length=1)]
    created_at: AwareDatetime
    baseline_start: date
    baseline_due: date
    current_start: date
    current_due: date
    acceptance_criteria: tuple[Text, ...]
    requirement_links: UniqueIds
    dependency_ids: UniqueIds
    on_critical_path: Annotated[bool, Field(strict=True)]
    description: Text | None = None
    """Free-text description, for example why a Work Item was reopened or blocked."""

    @model_validator(mode="after")
    def _check_history_order_and_hours(self) -> Self:
        """Status history is in time order; hours are logged once per week and person."""
        times = [change.changed_at for change in self.status_history]
        if any(later < earlier for earlier, later in pairwise(times)):
            msg = "status_history must be in non-decreasing changed_at order"
            raise ValueError(msg)
        keys = [(entry.week, entry.person_id) for entry in self.logged_hours]
        if len(set(keys)) != len(keys):
            msg = "logged_hours must have at most one entry per week and person"
            raise ValueError(msg)
        return self
