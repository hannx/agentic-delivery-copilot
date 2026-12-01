"""The Follow-up query tools: in-process SDK tools over the session bound to the run (AD-15)."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from claude_agent_sdk import SdkMcpTool

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.context import CleansingStatus, Dependency, Sku, UatScenario
from delivery_contracts.facts import FactRegistry
from delivery_contracts.work_items import WorkItem
from delivery_copilot.agents.query_tools import QUERY_TOOLS, bind_query_session
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.domain.guards import check_tool_is_internal
from delivery_copilot.domain.query_session import (
    DependencyQueryResult,
    QuerySession,
    SkuRankingResult,
    WorkstreamHoursResult,
)
from delivery_copilot.domain.runs import WeekSnapshot

TOOL_NAMES = (
    "rank_skus_by_blocked_uat_scenarios",
    "hours_by_work_item",
    "work_items_blocked_by_dependency",
)


def _tool(name: str) -> SdkMcpTool[Any]:
    [found] = [sdk_tool for sdk_tool in QUERY_TOOLS if sdk_tool.name == name]
    return found


# Any: SDK tool handlers take and return untyped JSON-like dicts.
def _call(name: str, args: dict[str, Any]) -> dict[str, Any]:
    async def run() -> dict[str, Any]:
        return await _tool(name).handler(args)

    return asyncio.run(run())


def _text(result: dict[str, Any]) -> str:
    [content] = result["content"]
    assert content["type"] == "text"
    text = content["text"]
    assert isinstance(text, str)
    return text


def _work_item(work_item_id: str, **changes: Any) -> WorkItem:
    raw: dict[str, Any] = {
        "work_item_id": work_item_id,
        "workstream_id": "WS-A",
        "title": "A title",
        "type": "Story",
        "owner_role": "Developer",
        "owner_id": "P-001",
        "estimate_hours": "8",
        "logged_hours": [{"week": 1, "person_id": "P-001", "hours": "2.5"}],
        "status_history": [{"status": "To Do", "changed_at": "2026-03-02T10:00:00+00:00"}],
        "created_at": "2026-03-02T10:00:00+00:00",
        "baseline_start": "2026-03-02",
        "baseline_due": "2026-03-20",
        "current_start": "2026-03-02",
        "current_due": "2026-03-20",
        "acceptance_criteria": ["A criterion"],
        "requirement_links": [],
        "dependency_ids": [],
        "on_critical_path": False,
    }
    raw.update(changes)
    return WorkItem.model_validate(raw)


@pytest.fixture
def registry() -> FactRegistry:
    return FactRegistry()


@pytest.fixture
def session(registry: FactRegistry) -> QuerySession:
    datasets: dict[str, list[Any]] = {
        "uat_scenarios": [
            UatScenario(
                scenario_id="UAT-1",
                title="T",
                blocking_sku_ids=("SKU-1",),
                primary_blocking_sku_id="SKU-1",
            )
        ],
        "skus": [
            Sku(
                sku_id="SKU-1",
                table_id="MD-1",
                description="A SKU",
                cleansing_status=CleansingStatus.IN_PROGRESS,
            )
        ],
        "work_items": [_work_item("WI-1", dependency_ids=["DEP-1"])],
        "dependencies": [
            Dependency.model_validate(
                {
                    "dependency_id": "DEP-1",
                    "description": "Needs something",
                    "owner_role": "Client lead",
                    "provider_type": "Client",
                    "needed_by": "2026-04-01",
                    "status": "Blocked",
                    "work_item_ids": [],
                }
            )
        ],
    }
    loaded: dict[str, ValidationResult[ContractModel]] = {
        name: ValidationResult(valid=tuple(records), quarantined=())
        for name, records in datasets.items()
    }
    snapshot = WeekSnapshot(program_id="PRG-T", week=1, datasets=loaded, gaps=())
    return QuerySession(snapshot, registry)


def test_the_query_tools_are_named_and_internal() -> None:
    assert tuple(sdk_tool.name for sdk_tool in QUERY_TOOLS) == TOOL_NAMES
    for sdk_tool in QUERY_TOOLS:
        result = check_tool_is_internal(sdk_tool.name, sdk_tool.description)
        assert result.passed, result.detail


def test_every_product_tool_is_internal_with_a_unique_name() -> None:
    names = [sdk_tool.name for sdk_tool in PRODUCT_TOOLS]
    assert set(TOOL_NAMES) <= set(names)
    assert len(names) == len(set(names))
    for sdk_tool in PRODUCT_TOOLS:
        assert check_tool_is_internal(sdk_tool.name, sdk_tool.description).passed


@pytest.mark.parametrize("name", TOOL_NAMES)
def test_a_tool_without_a_bound_session_returns_an_error(name: str) -> None:
    result = _call(name, {"workstream_id": "WS-A"} if name == "hours_by_work_item" else {})
    assert result["is_error"] is True
    assert _text(result) == "no Weekly Run is open for questions"


def test_the_ranking_tool_returns_the_session_result_as_json(
    session: QuerySession, registry: FactRegistry
) -> None:
    with bind_query_session(session):
        result = _call("rank_skus_by_blocked_uat_scenarios", {})
    assert "is_error" not in result
    parsed = SkuRankingResult.model_validate_json(_text(result))
    assert parsed.pareto_sku_ids == ("SKU-1",)
    assert parsed.rows[0].blocked_scenarios.fact_id == "sku_blocked_scenarios.sku.sku_1"
    assert parsed.rows[0].blocked_scenarios.text == "1"
    assert parsed.rows[0].blocked_scenarios.fact_id in registry


def test_the_hours_tool_answers_for_a_workstream(
    session: QuerySession, registry: FactRegistry
) -> None:
    with bind_query_session(session):
        result = _call("hours_by_work_item", {"workstream_id": "WS-A"})
    parsed = WorkstreamHoursResult.model_validate_json(_text(result))
    assert parsed.logged_hours.text == "2.5 h"
    assert parsed.logged_hours.fact_id in registry


def test_the_dependency_tool_answers_with_and_without_an_id(session: QuerySession) -> None:
    with bind_query_session(session):
        one = _call("work_items_blocked_by_dependency", {"dependency_id": "DEP-1"})
        blocked = _call("work_items_blocked_by_dependency", {})
    assert DependencyQueryResult.model_validate_json(_text(one)) == (
        DependencyQueryResult.model_validate_json(_text(blocked))
    )
    [found] = DependencyQueryResult.model_validate_json(_text(one)).dependencies
    assert found.work_item_count.text == "1"


def test_a_query_error_is_returned_as_an_error_and_registers_nothing(
    session: QuerySession, registry: FactRegistry
) -> None:
    with bind_query_session(session):
        result = _call("hours_by_work_item", {"workstream_id": "WS-Q"})
    assert result["is_error"] is True
    assert _text(result) == "unknown Workstream WS-Q"
    assert len(registry) == 0


@pytest.mark.parametrize(
    ("name", "args"),
    [
        ("hours_by_work_item", {}),
        ("hours_by_work_item", {"workstream_id": ""}),
        ("hours_by_work_item", {"workstream_id": 7}),
        ("hours_by_work_item", {"workstream_id": "WS-A", "extra": 1}),
        ("work_items_blocked_by_dependency", {"dependency_id": "DEP 1"}),
        ("rank_skus_by_blocked_uat_scenarios", {"week": 1}),
    ],
)
def test_invalid_arguments_are_returned_as_an_error(
    name: str, args: dict[str, Any], session: QuerySession, registry: FactRegistry
) -> None:
    with bind_query_session(session):
        result = _call(name, args)
    assert result["is_error"] is True
    assert _text(result).startswith("invalid arguments: ")
    assert len(registry) == 0


def test_the_binding_ends_with_its_block(session: QuerySession) -> None:
    with bind_query_session(session):
        pass
    result = _call("rank_skus_by_blocked_uat_scenarios", {})
    assert result["is_error"] is True


def test_the_input_schema_names_the_arguments() -> None:
    schema = _tool("hours_by_work_item").input_schema
    assert isinstance(schema, dict)
    assert json.loads(json.dumps(schema))["required"] == ["workstream_id"]
