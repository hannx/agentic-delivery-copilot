"""Master Data: table readiness, Item Master SKUs, the SKU-to-UAT map and the Pareto answer."""

from __future__ import annotations

import random
from dataclasses import replace
from decimal import Decimal

import pytest

from delivery_contracts.context import CleansingStatus, ReadinessStatus, UatScenario
from mcp_delivery_data.master_data import (
    BLOCKED_SCENARIOS,
    FOLLOW_UP_QUESTION,
    ITEM_MASTER_ID,
    READY_BY_WEEK,
    SCENARIO_COUNT,
    SKU_COUNT,
    SkuPlan,
    TablePlan,
    critical_ready_week,
    follow_up_answer,
    pareto_skus,
    plan_skus,
    plan_tables,
    plan_uat,
    render_skus,
    render_tables,
)

WEEKS = range(1, 11)


def _rng(seed: int = 7) -> random.Random:
    """Return a seeded random source; reproducible test data, not cryptography."""
    return random.Random(seed)  # noqa: S311


def _scenario(number: int, primary: str | None, *others: str) -> UatScenario:
    blocking = () if primary is None else (primary, *others)
    return UatScenario(
        scenario_id=f"UAT-{number:03d}",
        title=f"Scenario {number}",
        blocking_sku_ids=blocking,
        primary_blocking_sku_id=primary,
    )


def _map(counts: dict[str, int], unblocked: int = 0) -> list[UatScenario]:
    scenarios: list[UatScenario] = []
    for sku_id, count in counts.items():
        scenarios += [_scenario(len(scenarios) + 1, sku_id) for _ in range(count)]
    scenarios += [_scenario(len(scenarios) + 1, None) for _ in range(unblocked)]
    return scenarios


# --- Pareto: hand-checked examples ---


def test_pareto_stops_when_eighty_percent_is_reached_exactly() -> None:
    assert pareto_skus(_map({"SKU-A": 5, "SKU-B": 3, "SKU-C": 1, "SKU-D": 1})) == (
        "SKU-A",
        "SKU-B",
    )


def test_pareto_breaks_ties_by_sku_id() -> None:
    assert pareto_skus(_map({"SKU-B": 2, "SKU-A": 2, "SKU-C": 1})) == ("SKU-A", "SKU-B")


def test_pareto_ignores_unblocked_scenarios() -> None:
    # 4 blocked: A=3 is 75%, so B is needed; 20 unblocked scenarios change nothing.
    assert pareto_skus(_map({"SKU-A": 3, "SKU-B": 1}, unblocked=20)) == ("SKU-A", "SKU-B")


def test_pareto_counts_only_primary_blockers() -> None:
    scenarios = [
        _scenario(1, "SKU-A", "SKU-Z"),
        _scenario(2, "SKU-A", "SKU-Z"),
        _scenario(3, "SKU-A"),
        _scenario(4, "SKU-A"),
        _scenario(5, "SKU-B", "SKU-Z"),
    ]
    assert pareto_skus(scenarios) == ("SKU-A",)


def test_pareto_needs_a_blocked_scenario() -> None:
    with pytest.raises(ValueError, match="blocked"):
        pareto_skus([])
    with pytest.raises(ValueError, match="blocked"):
        pareto_skus(_map({}, unblocked=3))


def test_pareto_refuses_a_blocked_scenario_without_primary() -> None:
    scenario = UatScenario(scenario_id="UAT-001", title="Order", blocking_sku_ids=("SKU-A",))
    with pytest.raises(ValueError, match="primary"):
        pareto_skus([scenario])


def test_follow_up_answer_holds_the_question_and_the_pareto_set() -> None:
    answer = follow_up_answer(_map({"SKU-A": 5, "SKU-B": 3, "SKU-C": 1, "SKU-D": 1}))
    assert answer.question == FOLLOW_UP_QUESTION
    assert "20%" in answer.question
    assert answer.pareto_sku_ids == ("SKU-A", "SKU-B")


# --- Table readiness ---


def _table(start: int, finish: int) -> TablePlan:
    return TablePlan("MD-02", "Customer Master", "Data Analyst", True, start, finish)


def _sku(sku_id: str, start: int, cleansed: int) -> SkuPlan:
    return SkuPlan(sku_id, "Steel bracket, small", start, cleansed)


def test_table_readiness_rises_from_start_to_finish() -> None:
    sku = _sku("SKU-10000", 1, 2)
    percents = [render_tables((_table(2, 5),), (sku,), week)[0].readiness_pct for week in WEEKS]
    assert percents == [Decimal(n) for n in (0, 25, 50, 75, 100, 100, 100, 100, 100, 100)]
    statuses = [render_tables((_table(2, 5),), (sku,), week)[0].readiness_status for week in (1, 3)]
    assert statuses == [ReadinessStatus.NOT_STARTED, ReadinessStatus.IN_PROGRESS]
    assert render_tables((_table(2, 5),), (sku,), 5)[0].readiness_status is ReadinessStatus.READY


def test_table_readiness_rounds_down_to_whole_percent() -> None:
    sku = _sku("SKU-10000", 1, 2)
    percents = [render_tables((_table(1, 3),), (sku,), week)[0].readiness_pct for week in (1, 2)]
    assert percents == [Decimal(33), Decimal(66)]


def _item_master() -> TablePlan:
    return TablePlan(ITEM_MASTER_ID, "Item Master", "Data Migration Specialist", True, 0, 0)


def test_item_master_readiness_is_the_floor_of_the_cleansed_share() -> None:
    skus = (_sku("SKU-10001", 2, 3), _sku("SKU-10002", 2, 5), _sku("SKU-10003", 4, 6))
    by_week = {week: render_tables((_item_master(),), skus, week)[0] for week in (1, 2, 3, 5, 6)}
    assert by_week[1].readiness_pct == 0
    assert by_week[1].readiness_status is ReadinessStatus.NOT_STARTED
    assert by_week[2].readiness_pct == 0
    assert by_week[2].readiness_status is ReadinessStatus.IN_PROGRESS
    assert by_week[3].readiness_pct == Decimal(33)
    assert by_week[5].readiness_pct == Decimal(66)
    assert by_week[6].readiness_pct == Decimal(100)
    assert by_week[6].readiness_status is ReadinessStatus.READY


def test_sku_cleansing_status_per_week() -> None:
    sku = _sku("SKU-10001", 3, 5)
    statuses = [render_skus((sku,), week)[0].cleansing_status for week in (2, 3, 4, 5)]
    assert statuses == [
        CleansingStatus.NOT_STARTED,
        CleansingStatus.IN_PROGRESS,
        CleansingStatus.IN_PROGRESS,
        CleansingStatus.CLEANSED,
    ]
    assert render_skus((sku,), 5)[0].table_id == ITEM_MASTER_ID


# --- Seeded plans ---


def test_eighteen_tables_fourteen_critical_with_item_master() -> None:
    tables = plan_tables(_rng())
    assert [t.table_id for t in tables] == [f"MD-{n:02d}" for n in range(1, 19)]
    assert sum(t.critical for t in tables) == 14
    item_master = next(t for t in tables if t.table_id == ITEM_MASTER_ID)
    assert item_master.name == "Item Master"
    assert item_master.critical


def test_forty_skus_with_unique_five_digit_ids() -> None:
    skus = plan_skus(_rng())
    assert len(skus) == SKU_COUNT == 40
    ids = [s.sku_id for s in skus]
    assert len(set(ids)) == 40
    assert ids == sorted(ids)
    assert all(len(i) == 9 and i.startswith("SKU-") and i[4:].isdigit() for i in ids)
    assert all(1 <= s.start_week < s.cleansed_week for s in skus)


def test_uat_map_blocks_most_scenarios_with_one_primary_each() -> None:
    sku_ids = tuple(s.sku_id for s in plan_skus(_rng()))
    scenarios = plan_uat(sku_ids, _rng())
    assert [s.scenario_id for s in scenarios] == [
        f"UAT-{n:03d}" for n in range(1, SCENARIO_COUNT + 1)
    ]
    blocked = [s for s in scenarios if s.blocking_sku_ids]
    assert len(blocked) == BLOCKED_SCENARIOS
    assert BLOCKED_SCENARIOS * 100 // SCENARIO_COUNT == 85
    for scenario in scenarios:
        assert 0 <= len(scenario.blocking_sku_ids) <= 3
        assert set(scenario.blocking_sku_ids) <= set(sku_ids)
        assert (scenario.primary_blocking_sku_id is None) == (not scenario.blocking_sku_ids)


def test_primary_blockers_are_skewed_to_a_minority_of_skus() -> None:
    sku_ids = tuple(s.sku_id for s in plan_skus(_rng()))
    pareto = pareto_skus(plan_uat(sku_ids, _rng()))
    assert len(pareto) * 2 < len(sku_ids)


def test_sku_descriptions_are_unique() -> None:
    descriptions = [s.description for s in plan_skus(_rng())]
    assert len(set(descriptions)) == len(descriptions)


@pytest.mark.parametrize("seed", range(20))
def test_baseline_tables_and_skus_are_ready_by_week_six(seed: int) -> None:
    rng = _rng(seed)
    tables, skus = plan_tables(rng), plan_skus(rng)
    assert READY_BY_WEEK == 6
    rendered = render_tables(tables, skus, READY_BY_WEEK)
    assert all(t.readiness_status is ReadinessStatus.READY for t in rendered)
    assert all(s.cleansing_status is CleansingStatus.CLEANSED for s in render_skus(skus, 6))


def test_critical_ready_week_is_the_first_week_all_critical_tables_are_ready() -> None:
    skus = (_sku("SKU-10001", 1, 3),)
    non_critical = TablePlan("MD-15", "Payment Terms", "Business Analyst", False, 1, 9)
    tables = (_item_master(), _table(1, 4), non_critical)
    assert critical_ready_week(tables, skus) == 4
    assert critical_ready_week((_table(1, 11),), skus) is None


def test_a_stalled_table_gains_its_pace_then_crawls() -> None:
    sku = _sku("SKU-10000", 1, 2)
    table = replace(_table(1, 4), stall_week=3, pace_points=33, crawl_points=3)
    percents = [render_tables((table,), (sku,), week)[0].readiness_pct for week in WEEKS]
    # Weeks 1-2 gain 33 each; from week 3 on, 3 points a week.
    assert percents == [Decimal(n) for n in (33, 66, 69, 72, 75, 78, 81, 84, 87, 90)]
    assert render_tables((table,), (sku,), 10)[0].readiness_status is ReadinessStatus.IN_PROGRESS


def test_a_stalled_table_never_passes_one_hundred() -> None:
    sku = _sku("SKU-10000", 1, 2)
    table = replace(_table(1, 4), stall_week=4, pace_points=40, crawl_points=10)
    percents = [render_tables((table,), (sku,), week)[0].readiness_pct for week in (2, 3, 4, 9)]
    assert percents == [Decimal(80), Decimal(100), Decimal(100), Decimal(100)]
