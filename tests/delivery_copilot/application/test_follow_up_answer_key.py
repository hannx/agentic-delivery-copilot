"""UJ-1: the SKU ranking tool's Pareto set equals the answer key on the development seed.

Each week of seed 42 is loaded through the real MCP source (in process); the ranking tool runs
on a query session bound to that week, and its Pareto SKU set must equal
``follow_up.pareto_sku_ids`` in ``evals/answer_keys/42/answer_key.json``, in order.
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client

from delivery_contracts.facts import FactRegistry
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.agents.query_tools import QUERY_TOOLS, bind_query_session
from delivery_copilot.domain.query_session import QuerySession, SkuRankingResult
from delivery_copilot.domain.runs import WeekSnapshot
from mcp_delivery_data.server import create_server

WEEKS = range(1, 11)


@pytest.fixture(scope="module")
def pareto_sku_ids() -> list[str]:
    path = Path(__file__).resolve().parents[3] / "evals" / "answer_keys" / "42" / "answer_key.json"
    ids = json.loads(path.read_text())["follow_up"]["pareto_sku_ids"]
    assert isinstance(ids, list)
    return [str(sku_id) for sku_id in ids]


@pytest.fixture(scope="module")
def snapshots() -> dict[int, WeekSnapshot]:
    server = create_server()
    source = McpSource(lambda: Client(server), timeout_seconds=30)

    async def load(week: int) -> WeekSnapshot:
        snapshot = await source.load_week("PRG-ERP", week)
        assert snapshot.gaps == ()
        return snapshot

    return {week: anyio.run(load, week) for week in WEEKS}


def _rank(session: QuerySession) -> SkuRankingResult:
    [ranking_tool] = [t for t in QUERY_TOOLS if t.name == "rank_skus_by_blocked_uat_scenarios"]

    # Any: SDK tool handlers return untyped JSON-like dicts.
    async def call() -> dict[str, Any]:
        return await ranking_tool.handler({})

    with bind_query_session(session):
        result = asyncio.run(call())
    assert "is_error" not in result
    return SkuRankingResult.model_validate_json(result["content"][0]["text"])


@pytest.mark.parametrize("week", WEEKS)
def test_the_pareto_set_equals_the_answer_key(
    week: int, snapshots: dict[int, WeekSnapshot], pareto_sku_ids: list[str]
) -> None:
    registry = FactRegistry()
    ranking = _rank(QuerySession(snapshots[week], registry))
    assert list(ranking.pareto_sku_ids) == pareto_sku_ids
    assert ranking.pareto_sku_count.text == str(len(pareto_sku_ids))
    for row in ranking.rows:
        assert row.blocked_scenarios.fact_id in registry
        assert row.cumulative_share.fact_id in registry
