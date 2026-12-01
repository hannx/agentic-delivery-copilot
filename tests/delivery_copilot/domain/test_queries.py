"""Deterministic Follow-up queries: hand-checked values, never from running the code (G-8)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from delivery_contracts.context import Dependency, UatScenario
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.queries import (
    PARETO_CUTOFF_PERCENT,
    QueryError,
    hours_by_work_item,
    rank_skus_by_blocked_scenarios,
    work_items_blocked_by_dependency,
)

WorkItemFactory = Callable[..., WorkItem]


def _at_ten(day: date) -> str:
    return datetime(day.year, day.month, day.day, 10, tzinfo=UTC).isoformat()


def _scenarios(counts: dict[str, int], unblocked: int = 0) -> list[UatScenario]:
    scenarios: list[UatScenario] = []
    for sku_id, count in counts.items():
        for _ in range(count):
            number = len(scenarios) + 1
            scenarios.append(
                UatScenario(
                    scenario_id=f"UAT-{number:03d}",
                    title=f"Scenario {number}",
                    blocking_sku_ids=(sku_id, "SKU-Z"),
                    primary_blocking_sku_id=sku_id,
                )
            )
    for _ in range(unblocked):
        number = len(scenarios) + 1
        scenarios.append(
            UatScenario(scenario_id=f"UAT-{number:03d}", title="Free", blocking_sku_ids=())
        )
    return scenarios


# --- SKU Pareto ranking ---


def test_the_cutoff_is_80_percent() -> None:
    assert PARETO_CUTOFF_PERCENT == 80


def test_skus_are_ranked_with_their_cumulative_share_and_pareto_set() -> None:
    ranking = rank_skus_by_blocked_scenarios(_scenarios({"C": 1, "B": 3, "A": 5, "D": 1}))
    assert ranking.total_blocked == 10
    assert [(row.sku_id, row.blocked_scenarios) for row in ranking.rows] == [
        ("A", 5),
        ("B", 3),
        ("C", 1),
        ("D", 1),
    ]
    assert [row.cumulative_share for row in ranking.rows] == [
        Decimal("0.5"),
        Decimal("0.8"),
        Decimal("0.9"),
        Decimal(1),
    ]
    assert ranking.pareto_sku_ids == ("A", "B")
    assert ranking.pareto_scenario_share == Decimal("0.8")


def test_ties_are_broken_by_sku_id() -> None:
    ranking = rank_skus_by_blocked_scenarios(_scenarios({"B": 2, "A": 2, "C": 1}))
    assert [row.sku_id for row in ranking.rows] == ["A", "B", "C"]
    assert ranking.pareto_sku_ids == ("A", "B")
    assert ranking.pareto_scenario_share == Decimal("0.8")


def test_each_row_lists_the_scenarios_it_is_primary_blocker_of() -> None:
    ranking = rank_skus_by_blocked_scenarios(_scenarios({"A": 2, "B": 1}))
    assert ranking.rows[0].scenario_ids == ("UAT-001", "UAT-002")
    assert ranking.rows[1].scenario_ids == ("UAT-003",)
    assert ranking.blocked_scenario_ids == ("UAT-001", "UAT-002", "UAT-003")


def test_unblocked_scenarios_are_ignored() -> None:
    ranking = rank_skus_by_blocked_scenarios(_scenarios({"A": 1, "B": 1}, unblocked=5))
    assert ranking.total_blocked == 2
    assert ranking.rows[0].cumulative_share == Decimal("0.5")
    assert ranking.pareto_sku_ids == ("A", "B")


def test_nothing_blocked_gives_an_empty_ranking() -> None:
    ranking = rank_skus_by_blocked_scenarios(_scenarios({}, unblocked=3))
    assert ranking.total_blocked == 0
    assert ranking.rows == ()
    assert ranking.pareto_sku_ids == ()
    assert ranking.pareto_scenario_share is None


def test_a_blocked_scenario_without_a_primary_blocker_is_a_query_error() -> None:
    scenario = UatScenario(scenario_id="UAT-9", title="T", blocking_sku_ids=("SKU-1",))
    with pytest.raises(
        QueryError, match="UAT scenario UAT-9 is blocked but has no primary blocking SKU"
    ):
        rank_skus_by_blocked_scenarios([scenario])


def test_a_query_error_is_a_copilot_error() -> None:
    assert issubclass(QueryError, CopilotError)


# --- hours by Work Item ---


def _hours(week: int, hours: str, person: str = "P-001") -> dict[str, object]:
    return {"week": week, "person_id": person, "hours": hours}


@pytest.fixture
def hours_items(work_item: WorkItemFactory) -> list[WorkItem]:
    return [
        work_item(
            "WI-X",
            estimate_hours="10",
            logged_hours=[_hours(2, "3"), _hours(3, "4.5"), _hours(4, "6")],
        ),
        work_item("WI-Y", estimate_hours=None, logged_hours=[_hours(3, "2")]),
        work_item("WI-Z", workstream_id="WS-B", logged_hours=[_hours(3, "40")]),
    ]


def test_hours_are_summed_per_work_item_of_the_workstream_up_to_the_week(
    hours_items: list[WorkItem],
) -> None:
    result = hours_by_work_item(hours_items, "WS-A", week=3, known_workstream_ids=())
    assert [(row.work_item_id, row.logged_hours, row.estimate_hours) for row in result.rows] == [
        ("WI-X", Decimal("7.5"), Decimal(10)),
        ("WI-Y", Decimal(2), None),
    ]
    assert result.total_logged_hours == Decimal("9.5")
    assert result.workstream_id == "WS-A"


def test_work_items_are_ordered_by_hours_then_id(work_item: WorkItemFactory) -> None:
    items = [
        work_item("WI-2", logged_hours=[_hours(1, "1")]),
        work_item("WI-1", logged_hours=[_hours(1, "1")]),
        work_item("WI-3", logged_hours=[_hours(1, "5")]),
    ]
    result = hours_by_work_item(items, "WS-A", week=1, known_workstream_ids=())
    assert [row.work_item_id for row in result.rows] == ["WI-3", "WI-1", "WI-2"]


def test_a_known_workstream_without_work_items_has_no_hours(hours_items: list[WorkItem]) -> None:
    result = hours_by_work_item(hours_items, "WS-C", week=3, known_workstream_ids=("WS-C",))
    assert result.rows == ()
    assert result.total_logged_hours == Decimal(0)


def test_an_unknown_workstream_is_a_query_error(hours_items: list[WorkItem]) -> None:
    with pytest.raises(QueryError, match="unknown Workstream WS-Q"):
        hours_by_work_item(hours_items, "WS-Q", week=3, known_workstream_ids=("WS-C",))


# --- Work Items blocked by a Dependency ---


def _dependency(dependency_id: str, status: str, work_item_ids: tuple[str, ...]) -> Dependency:
    return Dependency.model_validate(
        {
            "dependency_id": dependency_id,
            "description": "Needs something",
            "owner_role": "Client lead",
            "provider_type": "Client",
            "needed_by": "2026-04-01",
            "status": status,
            "work_item_ids": work_item_ids,
        }
    )


@pytest.fixture
def dependency_items(work_item: WorkItemFactory) -> list[WorkItem]:
    blocked = [
        {"status": "To Do", "changed_at": _at_ten(date(2026, 3, 2))},
        {"status": "Blocked", "changed_at": _at_ten(date(2026, 3, 9))},
    ]
    return [
        work_item("WI-2"),
        work_item("WI-1", on_critical_path=True, status_history=blocked),
        work_item("WI-3", dependency_ids=["DEP-1"]),
        work_item("WI-4"),
    ]


def test_a_dependency_lists_the_union_of_its_work_items(dependency_items: list[WorkItem]) -> None:
    dependencies = [_dependency("DEP-1", "Open", ("WI-2", "WI-1"))]
    [found] = work_items_blocked_by_dependency(dependencies, dependency_items, "DEP-1")
    assert found.dependency_id == "DEP-1"
    assert found.status.value == "Open"
    assert [(row.work_item_id, row.status.value, row.on_critical_path) for row in found.rows] == [
        ("WI-1", "Blocked", True),
        ("WI-2", "To Do", False),
        ("WI-3", "To Do", False),
    ]
    assert found.critical_count == 1
    assert found.missing_work_item_ids == ()


def test_a_listed_work_item_that_did_not_load_is_named_as_missing(
    dependency_items: list[WorkItem],
) -> None:
    dependencies = [_dependency("DEP-1", "Blocked", ("WI-1", "WI-9"))]
    [found] = work_items_blocked_by_dependency(dependencies, dependency_items, "DEP-1")
    assert [row.work_item_id for row in found.rows] == ["WI-1", "WI-3"]
    assert found.missing_work_item_ids == ("WI-9",)


def test_without_an_id_every_blocked_dependency_is_listed_by_id(
    dependency_items: list[WorkItem],
) -> None:
    dependencies = [
        _dependency("DEP-3", "Blocked", ("WI-4",)),
        _dependency("DEP-1", "Blocked", ("WI-1",)),
        _dependency("DEP-2", "Open", ("WI-2",)),
    ]
    found = work_items_blocked_by_dependency(dependencies, dependency_items, None)
    assert [dependency.dependency_id for dependency in found] == ["DEP-1", "DEP-3"]


def test_an_unknown_dependency_is_a_query_error(dependency_items: list[WorkItem]) -> None:
    with pytest.raises(QueryError, match="unknown Dependency DEP-7"):
        work_items_blocked_by_dependency([], dependency_items, "DEP-7")
