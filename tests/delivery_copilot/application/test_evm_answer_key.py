"""EVM and Earned Schedule facts match the answer key for every week of seed 42.

Each week is loaded through the real MCP source (in process) and computed by the discovered
compute steps; the answer key (``evals/answer_keys/42/answer_key.json``, written by the
generator's independent formulas) is read as JSON. Money must match within 0.01, ratios and
weeks within 0.0001. Seed 42 never slips a full week, so no schedule Signal is raised.
"""

from __future__ import annotations

import json
import tomllib
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client

from delivery_contracts.answer_key import SignalCategory
from delivery_contracts.facts import fact_id
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from delivery_copilot.domain.facts import resolve_fact
from mcp_delivery_data.server import create_server

WEEKS = range(1, 11)
MONEY = Decimal("0.01")
RATIO = Decimal("0.0001")
FIGURES = {
    "cost_variance": MONEY,
    "schedule_variance": MONEY,
    "cpi": RATIO,
    "spi": RATIO,
    "etc": MONEY,
    "earned_schedule": RATIO,
    "schedule_variance_time": RATIO,
    "spi_time": RATIO,
}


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


def _scope(scope_id: str) -> tuple[str, ...]:
    return ("program",) if scope_id == "PRG-ERP" else ("workstream", scope_id)


@pytest.mark.parametrize("week", WEEKS)
def test_evm_figures_match_the_answer_key(
    week: int, computed: dict[int, ComputeResult], answer_key: dict[int, dict[str, Any]]
) -> None:
    result = computed[week]
    assert result.failure_of("evm") is None
    for evm in answer_key[week]["finance"]["evm"]:
        scope = _scope(evm["scope_id"])
        for namespace, tolerance in FIGURES.items():
            identifier = fact_id(namespace, *scope)
            expected = evm[namespace]
            if expected is None:
                assert identifier not in result.registry, identifier
                continue
            shown = resolve_fact(result.registry, identifier).value
            assert abs(shown - Decimal(expected)) <= tolerance, (identifier, shown, expected)


@pytest.mark.parametrize("week", WEEKS)
def test_seed_42_raises_no_schedule_signal(week: int, computed: dict[int, ComputeResult]) -> None:
    assert not [
        signal
        for signal in computed[week].signals
        if signal.category is SignalCategory.RISK_AND_STATUS
    ]


def test_every_scope_of_week_7_has_the_story_figures(computed: dict[int, ComputeResult]) -> None:
    registry = computed[7].registry
    for scope_id in ("PRG-ERP", "WS-FIN", "WS-INT", "WS-SCM", "WS-TST"):
        for namespace in ("cost_variance", "schedule_variance", "schedule_variance_time"):
            assert fact_id(namespace, *_scope(scope_id)) in registry
