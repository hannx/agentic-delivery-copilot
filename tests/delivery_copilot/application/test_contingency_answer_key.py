"""Contingency drawdowns reconcile and unlinked ones match the answer key, every week of seed 42.

Each week is loaded through the real MCP source (in process) and computed by the discovered
compute steps; the answer key (``evals/answer_keys/42/answer_key.json``) is read as JSON.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client

from delivery_contracts.answer_key import SignalCategory
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from mcp_delivery_data.server import create_server

WEEKS = range(1, 11)
UNLINKED = "Unlinked contingency drawdown"


# Any: the answer key is read as raw JSON, whose values vary by key.
@pytest.fixture(scope="module")
def answer_key() -> dict[int, dict[str, Any]]:
    path = Path(__file__).resolve().parents[3] / "evals" / "answer_keys" / "42" / "answer_key.json"
    data = json.loads(path.read_text())
    return {week["week"]: week for week in data["weeks"]}


@pytest.fixture(scope="module")
def computed() -> dict[int, ComputeResult]:
    root = Path(__file__).resolve().parents[3]
    with (root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        config = ProgramConfig.model_validate(tomllib.load(file))
    server = create_server()
    source = McpSource(lambda: Client(server), timeout_seconds=30)
    steps = discover_compute_steps()

    async def load(week: int) -> ComputeResult:
        snapshot = await source.load_week("PRG-ERP", week)
        assert snapshot.gaps == ()
        return run_compute(ComputeInputs(snapshot=snapshot, config=config), steps)

    return {week: anyio.run(load, week) for week in WEEKS}


@pytest.mark.parametrize("week", WEEKS)
def test_linked_plus_unlinked_is_contingency_used(
    week: int, computed: dict[int, ComputeResult]
) -> None:
    result = computed[week]
    assert result.failure_of("contingency") is None
    registry = result.registry
    total = (
        registry.get("contingency_linked.program").value
        + registry.get("contingency_unlinked.program").value
    )
    assert total == registry.get("contingency_used.program").value


@pytest.mark.parametrize("week", WEEKS)
def test_unlinked_drawdown_signals_match_the_answer_key_defects(
    week: int, computed: dict[int, ComputeResult], answer_key: dict[int, dict[str, Any]]
) -> None:
    expected = {
        drawdown_id
        for defect in answer_key[week]["data_defects"]
        if defect["defect_type"] == UNLINKED
        for drawdown_id in defect["drawdown_ids"]
    }
    found = {
        drawdown_id
        for signal in computed[week].signals
        if signal.category is SignalCategory.DATA_QUALITY
        for drawdown_id in signal.anchors.drawdown_ids
    }
    assert found == expected


def test_week_8_flags_cd_018(computed: dict[int, ComputeResult]) -> None:
    [signal] = [s for s in computed[8].signals if s.anchors.drawdown_ids]
    assert signal.anchors.drawdown_ids == ("CD-018",)
    assert "contingency_drawdown.drawdown.cd_018" in computed[8].registry
