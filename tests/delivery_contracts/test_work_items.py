"""Work Item model: fields, optional Estimate, status history, dates and links."""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.work_items import (
    StatusChange,
    WeeklyHours,
    WorkItem,
    WorkItemSeverity,
    WorkItemStatus,
    WorkItemType,
)

EXPECTED_FIELDS = {
    "work_item_id",
    "workstream_id",
    "title",
    "type",
    "severity",
    "owner_role",
    "owner_id",
    "estimate_hours",
    "logged_hours",
    "status_history",
    "created_at",
    "baseline_start",
    "baseline_due",
    "current_start",
    "current_due",
    "acceptance_criteria",
    "requirement_links",
    "dependency_ids",
    "on_critical_path",
    "description",
}


def _work_item(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "work_item_id": "INT-402",
        "workstream_id": "WS-INT",
        "title": "Customer master interface",
        "type": "Story",
        "severity": "High",
        "owner_role": "Integration Developer",
        "owner_id": "P-007",
        "estimate_hours": "40",
        "logged_hours": [{"week": 1, "person_id": "P-007", "hours": "12.5"}],
        "status_history": [
            {"status": "To Do", "changed_at": "2026-03-02T09:00:00+01:00"},
            {"status": "Done", "changed_at": "2026-03-10T17:00:00+01:00"},
            {"status": "Reopened", "changed_at": "2026-03-12T10:00:00+01:00"},
        ],
        "created_at": "2026-03-02T09:00:00+01:00",
        "baseline_start": "2026-03-02",
        "baseline_due": "2026-03-20",
        "current_start": "2026-03-04",
        "current_due": "2026-03-27",
        "acceptance_criteria": ["Customer records sync nightly"],
        "requirement_links": ["FR-12", "NFR-3"],
        "dependency_ids": ["DEP-03"],
        "on_critical_path": True,
    }
    return record | overrides


def test_work_item_has_the_listed_fields() -> None:
    assert set(WorkItem.model_fields) == EXPECTED_FIELDS


def test_work_item_parses_into_typed_values() -> None:
    item = WorkItem.model_validate(_work_item())

    assert item.work_item_id == "INT-402"
    assert item.type is WorkItemType.STORY
    assert item.severity is WorkItemSeverity.HIGH
    assert item.estimate_hours == Decimal(40)
    assert item.logged_hours == (WeeklyHours(week=1, person_id="P-007", hours=Decimal("12.5")),)
    assert item.status_history[-1].status is WorkItemStatus.REOPENED
    assert item.created_at.utcoffset() == timedelta(hours=1)
    assert item.current_due == date(2026, 3, 27)
    assert item.requirement_links == ("FR-12", "NFR-3")
    assert item.on_critical_path is True


def test_estimate_is_optional() -> None:
    record = _work_item()
    del record["estimate_hours"]
    assert WorkItem.model_validate(record).estimate_hours is None


def test_description_is_optional_free_text() -> None:
    assert WorkItem.model_validate(_work_item()).description is None
    record = _work_item(description="Cosmetic: logo position on the invoice print form")
    assert WorkItem.model_validate(record).description == (
        "Cosmetic: logo position on the invoice print form"
    )
    with pytest.raises(ValidationError):
        WorkItem.model_validate(_work_item(description="   "))


def test_status_history_needs_at_least_one_entry() -> None:
    with pytest.raises(ValidationError):
        WorkItem.model_validate(_work_item(status_history=[]))


@pytest.mark.parametrize(
    "overrides",
    [
        {"type": "Saga"},
        {"severity": "Apocalyptic"},
        {"created_at": "2026-03-02T09:00:00"},
        {"estimate_hours": "-1"},
        {"dependency_ids": [" DEP-03"]},
    ],
)
def test_invalid_values_are_rejected(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        WorkItem.model_validate(_work_item(**overrides))


def test_status_change_rejects_naive_datetime() -> None:
    with pytest.raises(ValidationError):
        StatusChange(status=WorkItemStatus.DONE, changed_at=datetime(2026, 3, 2, 9))


def test_status_change_accepts_aware_datetime() -> None:
    change = StatusChange(
        status=WorkItemStatus.DONE, changed_at=datetime(2026, 3, 2, 9, tzinfo=UTC)
    )
    assert change.changed_at.tzinfo is UTC


def test_severity_is_optional() -> None:
    record = _work_item(type="Task")
    del record["severity"]
    assert WorkItem.model_validate(record).severity is None


def test_status_history_may_repeat_a_timestamp() -> None:
    history = [
        {"status": "To Do", "changed_at": "2026-03-02T09:00:00+01:00"},
        {"status": "In Progress", "changed_at": "2026-03-02T08:00:00+00:00"},
    ]
    assert len(WorkItem.model_validate(_work_item(status_history=history)).status_history) == 2


def test_status_history_out_of_order_is_rejected() -> None:
    history = [
        {"status": "Done", "changed_at": "2026-03-10T17:00:00+01:00"},
        {"status": "To Do", "changed_at": "2026-03-02T09:00:00+01:00"},
    ]
    with pytest.raises(ValidationError, match="status_history"):
        WorkItem.model_validate(_work_item(status_history=history))


def test_logged_hours_allow_one_entry_per_week_and_person() -> None:
    hours = [
        {"week": 1, "person_id": "P-007", "hours": "4"},
        {"week": 1, "person_id": "P-008", "hours": "4"},
        {"week": 2, "person_id": "P-007", "hours": "4"},
    ]
    assert len(WorkItem.model_validate(_work_item(logged_hours=hours)).logged_hours) == 3


def test_logged_hours_twice_for_one_week_and_person_is_rejected() -> None:
    hours = [
        {"week": 1, "person_id": "P-007", "hours": "4"},
        {"week": 1, "person_id": "P-007", "hours": "2"},
    ]
    with pytest.raises(ValidationError, match="logged_hours"):
        WorkItem.model_validate(_work_item(logged_hours=hours))


@pytest.mark.parametrize("field", ["requirement_links", "dependency_ids"])
def test_id_lists_reject_duplicates(field: str) -> None:
    with pytest.raises(ValidationError, match="unique"):
        WorkItem.model_validate(_work_item(**{field: ["X-1", "X-1"]}))


def test_inverted_date_ranges_stay_valid() -> None:
    item = WorkItem.model_validate(
        _work_item(baseline_start="2026-03-20", baseline_due="2026-03-02", current_due="2026-03-01")
    )
    assert item.baseline_due < item.baseline_start


@pytest.mark.parametrize("bad_hours", [4.5, True])
def test_weekly_hours_reject_float_and_bool(bad_hours: object) -> None:
    hours = [{"week": 1, "person_id": "P-007", "hours": bad_hours}]
    with pytest.raises(ValidationError):
        WorkItem.model_validate(_work_item(logged_hours=hours))


@pytest.mark.parametrize("bad_flag", ["yes", 1, "true", 0])
def test_on_critical_path_is_a_strict_bool(bad_flag: object) -> None:
    with pytest.raises(ValidationError):
        WorkItem.model_validate(_work_item(on_critical_path=bad_flag))
