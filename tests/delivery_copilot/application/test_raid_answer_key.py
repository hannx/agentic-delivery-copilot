"""SL-5: the blocked Item Master Dependency is flagged by code exactly when the answer key says.

Each week of seed 42 is loaded through the real MCP source (in process) and computed by the
discovered compute steps; the answer key (``evals/answer_keys/42/answer_key.json``) is read as
JSON. The code RAID Signal must appear in exactly the weeks the answer key expects the SL-5
Signal, with the same category, anchors and level.
"""

from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from mcp_delivery_data.server import create_server

WEEKS = range(1, 11)
STORYLINE = "SL-5"


@pytest.fixture(scope="module")
def expected() -> dict[int, list[dict[str, Any]]]:
    path = Path(__file__).resolve().parents[3] / "evals" / "answer_keys" / "42" / "answer_key.json"
    data = json.loads(path.read_text())
    return {
        week["week"]: [
            signal for signal in week["signals"] if signal.get("storyline_id") == STORYLINE
        ]
        for week in data["weeks"]
    }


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


def _raid(result: ComputeResult) -> list[Signal]:
    return [s for s in result.signals if s.category is SignalCategory.RISK_AND_STATUS]


def test_the_raid_signal_appears_exactly_in_weeks_5_to_10(
    computed: dict[int, ComputeResult], expected: dict[int, list[dict[str, Any]]]
) -> None:
    expected_weeks = {week for week, signals in expected.items() if signals}
    assert expected_weeks == set(range(5, 11))
    assert {week for week, result in computed.items() if _raid(result)} == expected_weeks


@pytest.mark.parametrize("week", range(5, 11))
def test_the_raid_signal_matches_the_answer_key(
    week: int, computed: dict[int, ComputeResult], expected: dict[int, list[dict[str, Any]]]
) -> None:
    [want] = expected[week]
    [signal] = _raid(computed[week])
    assert signal.category is SignalCategory(want["category"])
    assert signal.anchors == SignalAnchors.model_validate(want["anchors"])
    assert signal.level is RiskLevel(want["level"])
    assert signal.level is RiskLevel.CRITICAL
    assert "Risk Score 20" in signal.description
