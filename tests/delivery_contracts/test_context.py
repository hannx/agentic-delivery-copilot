"""Program context: milestones, Assumptions, Dependencies, Master Data, SKUs and UAT."""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.context import (
    Assumption,
    AssumptionStatus,
    CleansingStatus,
    Dependency,
    DependencyProviderType,
    DependencyStatus,
    MasterDataTable,
    Milestone,
    ReadinessStatus,
    Sku,
    UatScenario,
)


def _uat(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "scenario_id": "UAT-014",
        "title": "Order to cash for spare parts",
        "blocking_sku_ids": ["SKU-1001", "SKU-1002"],
        "primary_blocking_sku_id": "SKU-1002",
    }
    return record | overrides


def test_milestone_with_optional_penalty_and_bonus() -> None:
    milestone = Milestone.model_validate(
        {
            "milestone_id": "MS-CUTOVER",
            "name": "Mock Cutover",
            "baseline_date": "2026-04-24",
            "forecast_date": "2026-05-01",
            "penalty": "25000.00",
        }
    )
    assert milestone.penalty == Decimal("25000.00")
    assert milestone.bonus is None


def test_milestone_penalty_rejects_float() -> None:
    with pytest.raises(ValidationError):
        Milestone.model_validate(
            {
                "milestone_id": "MS-CUTOVER",
                "name": "Mock Cutover",
                "baseline_date": "2026-04-24",
                "forecast_date": "2026-05-01",
                "penalty": 25000.5,
            }
        )


def _assumption(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "assumption_id": "AS-02",
        "description": "Client provides test data by week 3",
        "owner_role": "Client Product Owner",
        "status_by_week": [
            {"week": 1, "status": "Open"},
            {"week": 3, "status": "Invalidated"},
        ],
    }
    return record | overrides


def _dependency(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "dependency_id": "DEP-03",
        "description": "Legacy CRM export",
        "owner_role": "Client IT Lead",
        "provider_type": "Client",
        "needed_by": "2026-03-20",
        "status": "Blocked",
        "work_item_ids": ["INT-402"],
        "milestone_id": "MS-CUTOVER",
    }
    return record | overrides


def _master_data(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "table_id": "MD-ITEM",
        "name": "Item Master",
        "owner_role": "Data Lead",
        "critical": True,
        "readiness_pct": "42.5",
        "readiness_status": "In progress",
    }
    return record | overrides


def test_assumption_has_owner_and_status_per_week() -> None:
    assumption = Assumption.model_validate(_assumption())
    assert assumption.owner_role == "Client Product Owner"
    assert [entry.status for entry in assumption.status_by_week] == [
        AssumptionStatus.OPEN,
        AssumptionStatus.INVALIDATED,
    ]
    assert [status.value for status in AssumptionStatus] == ["Open", "Validated", "Invalidated"]


@pytest.mark.parametrize(
    "status_by_week",
    [
        [],
        [{"week": 1, "status": "Open"}, {"week": 1, "status": "Validated"}],
        [{"week": 2, "status": "Open"}, {"week": 1, "status": "Validated"}],
        [{"week": 1, "status": "Maybe"}],
    ],
    ids=["empty", "same-week-twice", "out-of-order", "bad-status"],
)
def test_assumption_status_by_week_is_one_ordered_status_per_week(
    status_by_week: list[dict[str, Any]],
) -> None:
    with pytest.raises(ValidationError):
        Assumption.model_validate(_assumption(status_by_week=status_by_week))


def test_dependency_has_owner_provider_type_status_and_links() -> None:
    dependency = Dependency.model_validate(_dependency())
    assert dependency.owner_role == "Client IT Lead"
    assert dependency.provider_type is DependencyProviderType.CLIENT
    assert dependency.status is DependencyStatus.BLOCKED
    assert dependency.work_item_ids == ("INT-402",)
    assert dependency.milestone_id == "MS-CUTOVER"
    assert [p.value for p in DependencyProviderType] == ["Workstream", "Client", "Third party"]
    assert [s.value for s in DependencyStatus] == ["Open", "Blocked", "Resolved"]


def test_dependency_milestone_is_optional() -> None:
    record = _dependency()
    del record["milestone_id"]
    assert Dependency.model_validate(record).milestone_id is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"provider_type": "Vendor"},
        {"status": "Late"},
        {"work_item_ids": ["INT-402", "INT-402"]},
    ],
)
def test_dependency_rejects_bad_values(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        Dependency.model_validate(_dependency(**overrides))


def test_master_data_table_and_sku_parse() -> None:
    table = MasterDataTable.model_validate(_master_data())
    sku = Sku.model_validate(
        {
            "sku_id": "SKU-1001",
            "table_id": "MD-ITEM",
            "description": "Hydraulic pump seal",
            "cleansing_status": "In Progress",
        }
    )
    assert table.name == "Item Master"
    assert table.critical is True
    assert table.readiness_pct == Decimal("42.5")
    assert table.readiness_status is ReadinessStatus.IN_PROGRESS
    assert [r.value for r in ReadinessStatus] == ["Not started", "In progress", "Ready"]
    assert sku.cleansing_status is CleansingStatus.IN_PROGRESS


@pytest.mark.parametrize(
    "overrides",
    [
        {"readiness_pct": "100.01"},
        {"readiness_pct": "-1"},
        {"readiness_pct": 42.5},
        {"readiness_pct": True},
        {"readiness_status": "Done"},
    ],
)
def test_master_data_table_rejects_bad_readiness(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        MasterDataTable.model_validate(_master_data(**overrides))


@pytest.mark.parametrize("field", ["penalty", "bonus"])
def test_milestone_penalty_and_bonus_cannot_be_negative(field: str) -> None:
    with pytest.raises(ValidationError):
        Milestone.model_validate(
            {
                "milestone_id": "MS-CUTOVER",
                "name": "Mock Cutover",
                "baseline_date": "2026-04-24",
                "forecast_date": "2026-05-01",
                field: "-1",
            }
        )


def test_uat_scenario_rejects_duplicate_blocking_skus() -> None:
    with pytest.raises(ValidationError, match="unique"):
        UatScenario.model_validate(_uat(blocking_sku_ids=["SKU-1002", "SKU-1002"]))


def test_uat_scenario_primary_sku_must_be_a_blocking_sku() -> None:
    assert UatScenario.model_validate(_uat()).primary_blocking_sku_id == "SKU-1002"
    with pytest.raises(ValidationError, match="blocking"):
        UatScenario.model_validate(_uat(primary_blocking_sku_id="SKU-9999"))


def test_uat_scenario_without_blockers_is_valid() -> None:
    scenario = UatScenario.model_validate(_uat(blocking_sku_ids=[], primary_blocking_sku_id=None))
    assert scenario.blocking_sku_ids == ()


@pytest.mark.parametrize("bad_flag", ["yes", 1, "true", 0])
def test_master_data_critical_is_a_strict_bool(bad_flag: object) -> None:
    with pytest.raises(ValidationError):
        MasterDataTable.model_validate(_master_data(critical=bad_flag))
