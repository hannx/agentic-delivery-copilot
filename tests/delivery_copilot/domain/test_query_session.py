"""The query session: runs a query on the week and registers every number as a fact (AD-5)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

import pytest

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.context import CleansingStatus, Dependency, Sku, UatScenario
from delivery_contracts.facts import (
    Fact,
    FactRegistry,
    FactRegistryError,
    FactUnit,
    SourceReference,
)
from delivery_contracts.program import Workstream
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.queries import QueryError
from delivery_copilot.domain.query_session import FactValue, QuerySession
from delivery_copilot.domain.runs import WeekSnapshot

WorkItemFactory = Callable[..., WorkItem]
WEEK = 3


def _at_ten(day: date) -> str:
    return datetime(day.year, day.month, day.day, 10, tzinfo=UTC).isoformat()


def _snapshot(**datasets: list[Any]) -> WeekSnapshot:
    loaded: dict[str, ValidationResult[ContractModel]] = {
        name: ValidationResult(valid=tuple(records), quarantined=())
        for name, records in datasets.items()
    }
    return WeekSnapshot(program_id="PRG-T", week=WEEK, datasets=loaded, gaps=())


def _session(**datasets: list[Any]) -> tuple[QuerySession, FactRegistry]:
    registry = FactRegistry()
    return QuerySession(_snapshot(**datasets), registry), registry


def _value(registry: FactRegistry, shown: FactValue) -> Fact:
    return registry.get(shown.fact_id)


# --- SKU ranking ---


def _scenarios(counts: dict[str, int], unblocked: int = 0) -> list[UatScenario]:
    scenarios: list[UatScenario] = []
    for sku_id, count in counts.items():
        for _ in range(count):
            number = len(scenarios) + 1
            scenarios.append(
                UatScenario(
                    scenario_id=f"UAT-{number:03d}",
                    title="Blocked",
                    blocking_sku_ids=(sku_id,),
                    primary_blocking_sku_id=sku_id,
                )
            )
    scenarios.extend(
        UatScenario(scenario_id=f"UAT-F{n}", title="Free", blocking_sku_ids=())
        for n in range(unblocked)
    )
    return scenarios


def _sku(sku_id: str) -> Sku:
    return Sku(
        sku_id=sku_id,
        table_id="MD-1",
        description="A SKU",
        cleansing_status=CleansingStatus.CLEANSED,
    )


def _skus(count: int, *named: str) -> list[Sku]:
    return [_sku(sku_id) for sku_id in named] + [_sku(f"SKU-{n:02d}") for n in range(count)]


def test_the_ranking_registers_every_number_as_a_fact() -> None:
    session, registry = _session(
        uat_scenarios=_scenarios({"SKU-A": 5, "SKU-B": 3, "SKU-C": 1, "SKU-D": 1}, unblocked=2),
        skus=_skus(36, "SKU-A", "SKU-B", "SKU-C", "SKU-D"),
    )
    result = session.rank_skus_by_blocked_uat_scenarios()
    assert [row.sku_id for row in result.rows] == ["SKU-A", "SKU-B", "SKU-C", "SKU-D"]
    assert [row.blocked_scenarios.text for row in result.rows] == ["5", "3", "1", "1"]
    assert [row.cumulative_share.text for row in result.rows] == [
        "50.0%",
        "80.0%",
        "90.0%",
        "100.0%",
    ]
    assert [row.in_pareto for row in result.rows] == [True, True, False, False]
    assert result.pareto_sku_ids == ("SKU-A", "SKU-B")
    assert result.blocked_scenarios == FactValue(fact_id="uat_blocked_scenarios.program", text="10")
    assert result.sku_count == FactValue(fact_id="sku_count.program", text="40")
    assert result.pareto_sku_count == FactValue(fact_id="pareto_sku_count.program", text="2")
    assert result.pareto_sku_share == FactValue(fact_id="pareto_sku_share.program", text="5.0%")
    assert result.pareto_scenario_share == FactValue(
        fact_id="pareto_scenario_share.program", text="80.0%"
    )
    first = result.rows[0]
    assert first.blocked_scenarios.fact_id == "sku_blocked_scenarios.sku.sku_a"
    assert first.cumulative_share.fact_id == "sku_cumulative_share.sku.sku_a"
    fact = _value(registry, first.blocked_scenarios)
    assert fact.value == Decimal(5)
    assert fact.unit is FactUnit.COUNT
    assert fact.sources == (
        SourceReference(
            dataset="uat_scenarios",
            record_ids=("UAT-001", "UAT-002", "UAT-003", "UAT-004", "UAT-005"),
        ),
    )
    share = _value(registry, first.cumulative_share)
    assert share.value == Decimal("0.5")
    assert share.unit is FactUnit.PERCENT
    assert share.derived_from == (
        "uat_blocked_scenarios.program",
        "sku_blocked_scenarios.sku.sku_a",
    )
    assert _value(registry, result.rows[2].cumulative_share).derived_from == (
        "uat_blocked_scenarios.program",
        "sku_blocked_scenarios.sku.sku_a",
        "sku_blocked_scenarios.sku.sku_b",
        "sku_blocked_scenarios.sku.sku_c",
    )
    assert result.pareto_scenario_share is not None
    assert _value(registry, result.pareto_scenario_share).derived_from == (
        "uat_blocked_scenarios.program",
        "sku_blocked_scenarios.sku.sku_a",
        "sku_blocked_scenarios.sku.sku_b",
    )
    assert result.pareto_sku_share is not None
    assert _value(registry, result.pareto_sku_share).derived_from == (
        "pareto_sku_count.program",
        "sku_count.program",
    )
    assert _value(registry, result.sku_count).sources == (SourceReference(dataset="skus"),)
    assert len(registry) == 4 * 2 + 5


def test_the_pareto_sku_share_is_the_pareto_count_over_all_skus() -> None:
    counts = {f"SKU-{n:02d}": 1 for n in range(8)}
    session, registry = _session(uat_scenarios=_scenarios(counts), skus=_skus(40))
    result = session.rank_skus_by_blocked_uat_scenarios()
    assert result.pareto_sku_count.text == "7"  # 7 of 8 is the first count reaching 80%
    assert result.pareto_sku_share is not None
    assert _value(registry, result.pareto_sku_share).value == Decimal(7) / Decimal(40)


def test_with_no_skus_loaded_the_pareto_sku_share_is_not_defined() -> None:
    session, registry = _session(uat_scenarios=_scenarios({"SKU-A": 1}), skus=[])
    result = session.rank_skus_by_blocked_uat_scenarios()
    assert result.sku_count.text == "0"
    assert result.pareto_sku_share is None
    assert result.pareto_scenario_share is not None
    assert "pareto_sku_share.program" not in registry


def test_a_pareto_sku_that_did_not_load_leaves_the_pareto_sku_share_undefined() -> None:
    session, registry = _session(
        uat_scenarios=_scenarios({"SKU-A": 4, "SKU-B": 1}), skus=_skus(0, "SKU-B")
    )
    result = session.rank_skus_by_blocked_uat_scenarios()
    assert result.pareto_sku_ids == ("SKU-A",)
    assert result.pareto_sku_share is None
    assert "pareto_sku_share.program" not in registry


@pytest.mark.parametrize(
    ("datasets", "query"),
    [
        (
            {"uat_scenarios": _scenarios({"--": 1}), "skus": _skus(1)},
            lambda s: s.rank_skus_by_blocked_uat_scenarios(),
        ),
        ({"work_items": [], "workstreams": []}, lambda s: s.hours_by_work_item("--")),
    ],
)
def test_an_id_with_no_letters_or_digits_is_a_query_error(
    datasets: dict[str, list[Any]], query: Callable[[QuerySession], object]
) -> None:
    session, registry = _session(**datasets)
    with pytest.raises(QueryError, match="ID -- has no letters or digits"):
        query(session)
    assert len(registry) == 0


def test_two_facts_with_one_id_and_different_values_in_one_batch_add_nothing() -> None:
    session, registry = _session()
    source = SourceReference(dataset="skus")
    first = Fact.model_validate(
        {
            "fact_id": "sku_count.program",
            "value": Decimal(1),
            "unit": FactUnit.COUNT,
            "sources": (source,),
        }
    )
    other = first.model_copy(update={"value": Decimal(2)})
    before = Fact.model_validate(
        {
            "fact_id": "pareto_sku_count.program",
            "value": Decimal(0),
            "unit": FactUnit.COUNT,
            "sources": (source,),
        }
    )
    with pytest.raises(FactRegistryError, match=r"sku_count\.program"):
        session._register([before, first, other])  # the batch rule itself
    assert len(registry) == 0
    session._register([first, first])
    assert len(registry) == 1


def test_nothing_blocked_registers_counts_but_no_share() -> None:
    session, registry = _session(uat_scenarios=_scenarios({}, unblocked=3), skus=_skus(4))
    result = session.rank_skus_by_blocked_uat_scenarios()
    assert result.rows == ()
    assert result.pareto_sku_ids == ()
    assert result.blocked_scenarios.text == "0"
    assert result.pareto_sku_count.text == "0"
    assert result.pareto_sku_share is None
    assert result.pareto_scenario_share is None
    assert {fact.fact_id for fact in registry} == {
        "uat_blocked_scenarios.program",
        "sku_count.program",
        "pareto_sku_count.program",
    }


def test_a_ranking_without_the_sku_dataset_is_a_query_error_and_registers_nothing() -> None:
    session, registry = _session(uat_scenarios=_scenarios({"SKU-A": 1}))
    with pytest.raises(QueryError, match="dataset skus did not load"):
        session.rank_skus_by_blocked_uat_scenarios()
    assert len(registry) == 0


def test_a_blocked_scenario_without_primary_registers_nothing() -> None:
    bad = UatScenario(scenario_id="UAT-X", title="T", blocking_sku_ids=("SKU-A",))
    session, registry = _session(uat_scenarios=[bad], skus=_skus(1))
    with pytest.raises(QueryError, match="no primary blocking SKU"):
        session.rank_skus_by_blocked_uat_scenarios()
    assert len(registry) == 0


def test_running_a_query_twice_reuses_its_facts() -> None:
    session, registry = _session(uat_scenarios=_scenarios({"SKU-A": 2}), skus=_skus(2))
    first = session.rank_skus_by_blocked_uat_scenarios()
    size = len(registry)
    assert session.rank_skus_by_blocked_uat_scenarios() == first
    assert len(registry) == size


def test_a_different_value_for_a_registered_fact_id_is_a_registry_error() -> None:
    session, registry = _session(uat_scenarios=_scenarios({"SKU-A": 2}), skus=_skus(2))
    registry.add(
        Fact.model_validate(
            {
                "fact_id": "sku_count.program",
                "value": Decimal(99),
                "unit": FactUnit.COUNT,
                "sources": (SourceReference(dataset="skus"),),
            }
        )
    )
    with pytest.raises(FactRegistryError, match=r"sku_count\.program"):
        session.rank_skus_by_blocked_uat_scenarios()
    assert len(registry) == 1


# --- hours by Work Item ---


def _hours(week: int, hours: str) -> dict[str, object]:
    return {"week": week, "person_id": "P-001", "hours": hours}


def _workstream(workstream_id: str) -> Workstream:
    return Workstream.model_validate(
        {"workstream_id": workstream_id, "program_id": "PRG-T", "name": "A Workstream"}
    )


def test_hours_by_work_item_register_hours_and_estimates(work_item: WorkItemFactory) -> None:
    items = [
        work_item(
            "WI-X",
            estimate_hours="10",
            logged_hours=[_hours(2, "3"), _hours(3, "4.5"), _hours(4, "1")],
        ),
        work_item("WI-Y", estimate_hours=None, logged_hours=[_hours(3, "2")]),
        work_item("WI-Z", workstream_id="WS-B", logged_hours=[_hours(3, "40")]),
    ]
    session, registry = _session(work_items=items)
    result = session.hours_by_work_item("WS-A")
    assert result.workstream_id == "WS-A"
    assert result.logged_hours == FactValue(
        fact_id="workstream_logged_hours.workstream.ws_a", text="9.5 h"
    )
    assert [
        (row.work_item_id, row.logged_hours.text, row.estimate_hours) for row in result.work_items
    ] == [
        (
            "WI-X",
            "7.5 h",
            FactValue(fact_id="work_item_estimate_hours.work_item.wi_x", text="10.0 h"),
        ),
        ("WI-Y", "2.0 h", None),
    ]
    logged = _value(registry, result.work_items[0].logged_hours)
    assert logged.fact_id == "work_item_logged_hours.work_item.wi_x"
    assert logged.value == Decimal("7.5")
    assert logged.sources == (
        SourceReference(dataset="work_items", record_ids=("WI-X",), workstream_id="WS-A"),
    )
    total = _value(registry, result.logged_hours)
    assert total.sources == (
        SourceReference(dataset="work_items", record_ids=("WI-X", "WI-Y"), workstream_id="WS-A"),
    )
    assert len(registry) == 4


def test_a_workstream_known_only_from_the_workstreams_dataset_has_zero_hours() -> None:
    session, _ = _session(work_items=[], workstreams=[_workstream("WS-C")])
    result = session.hours_by_work_item("WS-C")
    assert result.work_items == ()
    assert result.logged_hours.text == "0.0 h"


def test_an_unknown_workstream_is_a_query_error(work_item: WorkItemFactory) -> None:
    session, registry = _session(work_items=[work_item("WI-1")])
    with pytest.raises(QueryError, match="unknown Workstream WS-Q"):
        session.hours_by_work_item("WS-Q")
    assert len(registry) == 0


def test_hours_without_work_items_is_a_query_error() -> None:
    session, _ = _session()
    with pytest.raises(QueryError, match="dataset work_items did not load"):
        session.hours_by_work_item("WS-A")


def test_work_items_whose_ids_give_one_fact_id_are_a_query_error(
    work_item: WorkItemFactory,
) -> None:
    session, registry = _session(work_items=[work_item("WI-1"), work_item("wi_1")])
    with pytest.raises(QueryError, match="give the same fact ID"):
        session.hours_by_work_item("WS-A")
    assert len(registry) == 0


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
        work_item("WI-1", on_critical_path=True, status_history=blocked),
        work_item("WI-2"),
        work_item("WI-3", dependency_ids=["DEP-1"]),
    ]


def test_a_dependency_registers_its_work_item_counts(dependency_items: list[WorkItem]) -> None:
    session, registry = _session(
        dependencies=[_dependency("DEP-1", "Blocked", ("WI-1", "WI-2"))],
        work_items=dependency_items,
    )
    [found] = session.work_items_blocked_by_dependency("DEP-1").dependencies
    assert found.dependency_id == "DEP-1"
    assert found.status == "Blocked"
    assert [(row.work_item_id, row.status, row.on_critical_path) for row in found.work_items] == [
        ("WI-1", "Blocked", True),
        ("WI-2", "To Do", False),
        ("WI-3", "To Do", False),
    ]
    assert found.work_item_count == FactValue(
        fact_id="dependency_work_items.dependency.dep_1", text="3"
    )
    assert found.critical_work_item_count == FactValue(
        fact_id="dependency_critical_work_items.dependency.dep_1", text="1"
    )
    assert _value(registry, found.work_item_count).sources == (
        SourceReference(dataset="dependencies", record_ids=("DEP-1",)),
        SourceReference(dataset="work_items", record_ids=("WI-1", "WI-2", "WI-3")),
    )
    assert _value(registry, found.critical_work_item_count).sources == (
        SourceReference(dataset="dependencies", record_ids=("DEP-1",)),
        SourceReference(dataset="work_items", record_ids=("WI-1",)),
    )


def test_a_dependency_with_no_loaded_work_item_cites_only_itself(
    dependency_items: list[WorkItem],
) -> None:
    session, registry = _session(
        dependencies=[_dependency("DEP-2", "Open", ("WI-9",))], work_items=dependency_items
    )
    [found] = session.work_items_blocked_by_dependency("DEP-2").dependencies
    assert found.missing_work_item_ids == ("WI-9",)
    assert found.work_item_count.text == "0"
    assert _value(registry, found.work_item_count).sources == (
        SourceReference(dataset="dependencies", record_ids=("DEP-2",)),
    )


def test_without_an_id_every_blocked_dependency_is_answered(
    dependency_items: list[WorkItem],
) -> None:
    session, _ = _session(
        dependencies=[
            _dependency("DEP-2", "Blocked", ("WI-2",)),
            _dependency("DEP-1", "Open", ("WI-1",)),
        ],
        work_items=dependency_items,
    )
    result = session.work_items_blocked_by_dependency(None)
    assert [found.dependency_id for found in result.dependencies] == ["DEP-2"]


def test_an_unknown_dependency_is_a_query_error(dependency_items: list[WorkItem]) -> None:
    session, registry = _session(dependencies=[], work_items=dependency_items)
    with pytest.raises(QueryError, match="unknown Dependency DEP-7"):
        session.work_items_blocked_by_dependency("DEP-7")
    assert len(registry) == 0


def test_dependencies_without_the_dataset_is_a_query_error(
    dependency_items: list[WorkItem],
) -> None:
    session, _ = _session(work_items=dependency_items)
    with pytest.raises(QueryError, match="dataset dependencies did not load"):
        session.work_items_blocked_by_dependency(None)


@pytest.mark.parametrize(
    ("datasets", "query"),
    [
        (
            {"uat_scenarios": _scenarios({"SKU-1": 2, "sku_1": 1}), "skus": _skus(2)},
            lambda s: s.rank_skus_by_blocked_uat_scenarios(),
        ),
        (
            {
                "dependencies": [
                    _dependency("DEP-1", "Blocked", ()),
                    _dependency("dep_1", "Blocked", ()),
                ],
                "work_items": [],
            },
            lambda s: s.work_items_blocked_by_dependency(None),
        ),
    ],
)
def test_sku_and_dependency_ids_that_give_one_fact_id_are_a_query_error(
    datasets: dict[str, list[Any]], query: Callable[[QuerySession], object]
) -> None:
    session, registry = _session(**datasets)
    with pytest.raises(QueryError, match="give the same fact ID"):
        query(session)
    assert len(registry) == 0
