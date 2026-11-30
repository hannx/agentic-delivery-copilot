"""Finance facts and overspend Signals match the answer key for every week of seed 42.

Each week is loaded through the real MCP source (in process) and computed by the discovered
compute steps; the answer key (``evals/answer_keys/42/answer_key.json``, written by the
generator's independent formulas) is read as JSON. Money must match within 0.01.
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

from delivery_contracts.answer_key import RiskLevel, SignalCategory
from delivery_contracts.facts import fact_id
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import FactCitation, Signal
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.domain.compute import ComputeInputs, ComputeResult, run_compute
from delivery_copilot.domain.facts import resolve_fact
from mcp_delivery_data.server import create_server

WEEKS = range(1, 11)
CENT = Decimal("0.01")
TENTH = Decimal("0.1")
HUNDRED = Decimal(100)
OVERSPEND = Decimal("1.15")
PROGRAM_FIGURES = (
    "planned_margin",
    "forecast_margin",
    "margin_vs_plan",
    "contingency_used",
    "contingency_remaining",
    "penalty_exposure",
    "bonus_at_risk",
)
SCOPE_FIGURES = {
    "planned_value": "planned_value",
    "earned_value": "earned_value",
    "actual_cost": "actual_cost",
    "budget": "budget_at_completion",
    "eac": "eac",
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


def _overspend(result: ComputeResult) -> tuple[Signal, ...]:
    """The run's category 3 Signals; other compute steps raise other categories."""
    return tuple(s for s in result.signals if s.category is SignalCategory.SYSTEMIC_OVERSPEND)


def _check(result: ComputeResult, identifier: str, expected: str | None) -> None:
    if expected is None:
        assert identifier not in result.registry, identifier
        return
    shown = resolve_fact(result.registry, identifier).value
    assert abs(shown - Decimal(expected)) <= CENT, (identifier, shown, expected)


@pytest.mark.parametrize("week", WEEKS)
def test_program_figures_match_the_answer_key(
    week: int, computed: dict[int, ComputeResult], answer_key: dict[int, dict[str, Any]]
) -> None:
    result, finance = computed[week], answer_key[week]["finance"]
    assert result.failures == ()
    for name in PROGRAM_FIGURES:
        _check(result, fact_id(name, "program"), finance[name])


@pytest.mark.parametrize("week", WEEKS)
def test_scope_figures_match_the_answer_key(
    week: int, computed: dict[int, ComputeResult], answer_key: dict[int, dict[str, Any]]
) -> None:
    result = computed[week]
    for evm in answer_key[week]["finance"]["evm"]:
        scope = _scope(evm["scope_id"])
        for namespace, key in SCOPE_FIGURES.items():
            _check(result, fact_id(namespace, *scope), evm[key])


@pytest.mark.parametrize("week", WEEKS)
def test_overspend_signals_match_the_answer_key_burn(
    week: int, computed: dict[int, ComputeResult], answer_key: dict[int, dict[str, Any]]
) -> None:
    expected = {
        evm["scope_id"]
        for evm in answer_key[week]["finance"]["evm"]
        if evm["scope_id"] != "PRG-ERP"
        and Decimal(evm["planned_value"])
        and Decimal(evm["actual_cost"]) / Decimal(evm["planned_value"]) > OVERSPEND
    }
    signals = _overspend(computed[week])
    assert {ws for signal in signals for ws in signal.anchors.workstream_ids} == expected


def test_week_4_raises_one_overspend_signal_for_integrations(
    computed: dict[int, ComputeResult],
) -> None:
    [signal] = _overspend(computed[4])
    assert signal.signal_id == "SIG-004-001"
    assert signal.level is RiskLevel.HIGH
    assert signal.anchors.workstream_ids == ("WS-INT",)
    assert signal.citations == (
        FactCitation(fact_id="burn_vs_plan.workstream.ws_int"),
        FactCitation(fact_id="actual_cost.workstream.ws_int"),
        FactCitation(fact_id="planned_value.workstream.ws_int"),
    )
    for citation in signal.citations:
        assert isinstance(citation, FactCitation)
        assert citation.fact_id in computed[4].registry


def test_week_3_has_no_overspend_signal_and_the_expected_margin_vs_plan(
    computed: dict[int, ComputeResult],
) -> None:
    assert _overspend(computed[3]) == ()
    margin = resolve_fact(computed[3].registry, "margin_vs_plan.program")
    assert margin.text == "EUR -182,234.70"


@pytest.mark.parametrize("week", WEEKS)
def test_workstream_burn_matches_the_answer_key_within_a_tenth_of_a_point(
    week: int, computed: dict[int, ComputeResult], answer_key: dict[int, dict[str, Any]]
) -> None:
    result = computed[week]
    for evm in answer_key[week]["finance"]["evm"]:
        if evm["scope_id"] == "PRG-ERP":
            continue
        identifier = fact_id("burn_vs_plan", "workstream", evm["scope_id"])
        planned = Decimal(evm["planned_value"])
        if not planned:
            assert identifier not in result.registry
            continue
        expected = Decimal(evm["actual_cost"]) / planned * HUNDRED
        shown = result.registry.get(identifier).value * HUNDRED
        assert abs(shown - expected) <= TENTH, (identifier, shown, expected)


@pytest.mark.parametrize("week", WEEKS)
def test_program_budget_is_the_answer_key_budget_at_completion(
    week: int, computed: dict[int, ComputeResult], answer_key: dict[int, dict[str, Any]]
) -> None:
    [program] = [e for e in answer_key[week]["finance"]["evm"] if e["scope_id"] == "PRG-ERP"]
    _check(computed[week], "budget.program", program["budget_at_completion"])
