"""Shared fixtures of the domain tests: a Work Item builder with valid defaults."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest

from delivery_contracts.work_items import WorkItem

# Any: overrides are raw source values of any WorkItem field, validated by the model.
WorkItemFactory = Callable[..., WorkItem]


def at_ten(day: date) -> str:
    """Return 10:00 UTC on ``day`` as an ISO timestamp."""
    return datetime(day.year, day.month, day.day, 10, tzinfo=UTC).isoformat()


def _build(work_item_id: str, **changes: Any) -> WorkItem:
    raw: dict[str, Any] = {
        "work_item_id": work_item_id,
        "workstream_id": "WS-A",
        "title": f"Title of {work_item_id}",
        "type": "Story",
        "owner_role": "Developer",
        "owner_id": "P-001",
        "estimate_hours": "8",
        "logged_hours": [],
        "status_history": [{"status": "To Do", "changed_at": at_ten(date(2026, 3, 2))}],
        "created_at": at_ten(date(2026, 3, 2)),
        "baseline_start": "2026-03-02",
        "baseline_due": "2026-03-20",
        "current_start": "2026-03-02",
        "current_due": "2026-03-20",
        "acceptance_criteria": [f"Criterion of {work_item_id}"],
        "requirement_links": [],
        "dependency_ids": [],
        "on_critical_path": False,
    }
    raw.update(changes)
    return WorkItem.model_validate(raw)


@pytest.fixture
def work_item() -> WorkItemFactory:
    """Build a valid Work Item; keyword arguments replace raw field values."""
    return _build
