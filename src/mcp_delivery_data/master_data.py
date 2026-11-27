"""Master Data: table readiness, Item Master SKUs, the SKU-to-UAT map and the Pareto answer.

Tables and SKUs are planned once (start and finish weeks) and rendered per week, so a
snapshot shows readiness and cleansing status as at that week only. The SKU-to-UAT map is
static: it says which SKUs each UAT scenario needs. Its Pareto set is the expected answer to
the Follow-up question (FR-10) and is never written into the data folder.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import Decimal

from delivery_contracts.answer_key import FollowUpAnswer
from delivery_contracts.context import (
    CleansingStatus,
    MasterDataTable,
    ReadinessStatus,
    Sku,
    UatScenario,
)
from mcp_delivery_data.structure import PROGRAM_WEEKS

PERCENT = 100
PARETO_SHARE_PCT = 80
"""The Pareto set covers at least this percentage of blocked UAT scenarios."""

ITEM_MASTER_ID = "MD-01"
"""The Item Master table; its readiness is derived from its SKUs' cleansing status."""

TABLE_SPECS: tuple[tuple[str, str, bool], ...] = (
    ("Item Master", "Data Migration Specialist", True),
    ("Customer Master", "Data Analyst", True),
    ("Supplier Master", "Data Analyst", True),
    ("Chart of Accounts", "Process Owner", True),
    ("Cost Centres", "Functional Consultant", True),
    ("Profit Centres", "Functional Consultant", True),
    ("Bill of Materials", "Business Analyst", True),
    ("Routings", "Business Analyst", True),
    ("Warehouse Locations", "Data Analyst", True),
    ("Price Lists", "Process Owner", True),
    ("Open Purchase Orders", "Data Migration Specialist", True),
    ("Open Sales Orders", "Data Migration Specialist", True),
    ("Fixed Assets", "Functional Consultant", True),
    ("Bank Accounts", "Process Owner", True),
    ("Sales Territories", "Business Analyst", False),
    ("Payment Terms", "Functional Consultant", False),
    ("Product Hierarchy Texts", "Data Analyst", False),
    ("Shipping Carriers", "Business Analyst", False),
)
"""Name, owner role and criticality of the 18 Master Data tables, in ID order."""

READY_BY_WEEK = 6
"""In the baseline every table is Ready and every SKU Cleansed by this week: SIT completes
in week 6, so UAT starts in week 7 (Assumption ASM-01). Story 1.6 plants the late tables."""

TABLE_START_WEEKS = (1, 3)
TABLE_DURATION_WEEKS = (2, 3)
"""Ranges (inclusive) of a table's start week and of the weeks until it is ready."""

SKU_COUNT = 40
SKU_NUMBER_RANGE = (10000, 99999)
SKU_START_WEEKS = (1, 4)
SKU_CLEANSING_WEEKS = (1, 2)
"""Ranges (inclusive) of a SKU's cleansing start week and of its cleansing duration."""
SKU_PRODUCTS = (
    "Steel bracket",
    "Copper fitting",
    "Brass valve",
    "Hydraulic hose",
    "Pump seal kit",
    "Bearing housing",
    "Drive belt",
    "Filter cartridge",
    "Control relay",
    "Pressure gauge",
    "Cable gland",
    "Flange gasket",
)
SKU_VARIANTS = ("small", "medium", "large", "heavy duty", "stainless", "coated")

SCENARIO_COUNT = 60
BLOCKED_SCENARIOS = 51
"""UAT scenarios blocked by at least one SKU: 85% of the 60."""
EXTRA_BLOCKERS = (0, 2)
"""Range (inclusive) of blocking SKUs a blocked scenario has besides its primary one."""
UAT_PROCESSES = (
    "Create sales order",
    "Confirm delivery",
    "Post goods receipt",
    "Approve purchase order",
    "Run stock count",
    "Transfer stock between sites",
    "Invoice customer",
    "Match supplier invoice",
    "Value inventory at month end",
    "Plan replenishment",
    "Ship to customer",
    "Return to supplier",
)
UAT_VARIANTS = ("standard", "rush order", "partial quantity", "foreign currency", "credit hold")

FOLLOW_UP_QUESTION = "Which 20% of SKUs block 80% of UAT scenarios?"


@dataclass(frozen=True)
class TablePlan:
    """A Master Data table and the weeks its readiness starts and reaches 100%.

    The Item Master ignores the weeks: its readiness comes from its SKUs. A table with a
    ``stall_week`` (planted by a storyline) gains ``pace_points`` a week from its start week,
    then only ``crawl_points`` a week from the stall week; its ``ready_week`` is then unused.
    """

    table_id: str
    name: str
    owner_role: str
    critical: bool
    start_week: int
    ready_week: int
    stall_week: int | None = None
    pace_points: int = 0
    crawl_points: int = 0


@dataclass(frozen=True)
class SkuPlan:
    """An Item Master SKU and the weeks its cleansing starts and finishes."""

    sku_id: str
    description: str
    start_week: int
    cleansed_week: int


def plan_tables(rng: random.Random) -> tuple[TablePlan, ...]:
    """Plan the 18 Master Data tables, each with a seeded start and ready week."""
    plans: list[TablePlan] = []
    for number, (name, owner_role, critical) in enumerate(TABLE_SPECS, start=1):
        table_id = f"MD-{number:02d}"
        start, ready = 0, 0
        if table_id != ITEM_MASTER_ID:
            start = rng.randint(*TABLE_START_WEEKS)
            ready = start + rng.randint(*TABLE_DURATION_WEEKS)
        plans.append(TablePlan(table_id, name, owner_role, critical, start, ready))
    return tuple(plans)


def plan_skus(rng: random.Random) -> tuple[SkuPlan, ...]:
    """Plan the Item Master SKUs with unique seeded 5-digit IDs, sorted by ID."""
    numbers = sorted(rng.sample(range(SKU_NUMBER_RANGE[0], SKU_NUMBER_RANGE[1] + 1), SKU_COUNT))
    combinations = [f"{product}, {variant}" for product in SKU_PRODUCTS for variant in SKU_VARIANTS]
    descriptions = rng.sample(combinations, SKU_COUNT)
    plans: list[SkuPlan] = []
    for number, description in zip(numbers, descriptions, strict=True):
        start = rng.randint(*SKU_START_WEEKS)
        cleansed = start + rng.randint(*SKU_CLEANSING_WEEKS)
        plans.append(SkuPlan(f"SKU-{number}", description, start, cleansed))
    return tuple(plans)


def plan_uat(sku_ids: Sequence[str], rng: random.Random) -> tuple[UatScenario, ...]:
    """Plan the static SKU-to-UAT map.

    A fixed number of scenarios is blocked; which ones is seeded. Each blocked scenario
    draws its primary blocker with Zipf-like weights (1/rank over a seeded SKU order), so a
    minority of SKUs block most scenarios, plus up to two other blocking SKUs drawn evenly.
    """
    ordered = sorted(sku_ids)
    ranking = rng.sample(ordered, len(ordered))
    weights = [1 / rank for rank in range(1, len(ranking) + 1)]
    blocked = set(rng.sample(range(SCENARIO_COUNT), BLOCKED_SCENARIOS))
    scenarios: list[UatScenario] = []
    for index in range(SCENARIO_COUNT):
        primary: str | None = None
        blocking: tuple[str, ...] = ()
        if index in blocked:
            primary = rng.choices(ranking, weights=weights)[0]
            others = [sku_id for sku_id in ordered if sku_id != primary]
            blocking = tuple(sorted((primary, *rng.sample(others, rng.randint(*EXTRA_BLOCKERS)))))
        process = UAT_PROCESSES[index // len(UAT_VARIANTS)]
        variant = UAT_VARIANTS[index % len(UAT_VARIANTS)]
        scenarios.append(
            UatScenario(
                scenario_id=f"UAT-{index + 1:03d}",
                title=f"{process} - {variant}",
                blocking_sku_ids=blocking,
                primary_blocking_sku_id=primary,
            )
        )
    return tuple(scenarios)


def cleansing_status(plan: SkuPlan, week: int) -> CleansingStatus:
    """Return the SKU's cleansing status at the end of ``week``."""
    if week < plan.start_week:
        return CleansingStatus.NOT_STARTED
    if week < plan.cleansed_week:
        return CleansingStatus.IN_PROGRESS
    return CleansingStatus.CLEANSED


def render_skus(plans: Iterable[SkuPlan], week: int) -> tuple[Sku, ...]:
    """Return the Item Master SKUs as known at the end of ``week``, sorted by ID."""
    skus = (
        Sku(
            sku_id=plan.sku_id,
            table_id=ITEM_MASTER_ID,
            description=plan.description,
            cleansing_status=cleansing_status(plan, week),
        )
        for plan in plans
    )
    return tuple(sorted(skus, key=lambda sku: sku.sku_id))


def render_tables(
    tables: Iterable[TablePlan], skus: Sequence[SkuPlan], week: int
) -> tuple[MasterDataTable, ...]:
    """Return the Master Data tables with readiness at the end of ``week``, sorted by ID."""
    records: list[MasterDataTable] = []
    for plan in tables:
        if plan.table_id == ITEM_MASTER_ID:
            pct, status = _item_master_readiness(skus, week)
        else:
            pct = _table_readiness(plan, week)
            status = _status_of(pct)
        records.append(
            MasterDataTable(
                table_id=plan.table_id,
                name=plan.name,
                owner_role=plan.owner_role,
                critical=plan.critical,
                readiness_pct=Decimal(pct),
                readiness_status=status,
            )
        )
    return tuple(sorted(records, key=lambda table: table.table_id))


def critical_ready_week(tables: Sequence[TablePlan], skus: Sequence[SkuPlan]) -> int | None:
    """Return the first week in which every critical table is Ready, or ``None`` if none."""
    for week in range(1, PROGRAM_WEEKS + 1):
        rendered = render_tables(tables, skus, week)
        if all(t.readiness_status is ReadinessStatus.READY for t in rendered if t.critical):
            return week
    return None


def _table_readiness(plan: TablePlan, week: int) -> int:
    """Whole percent of the table ready: linear from its start week to its ready week.

    A stalled table follows its pace until the stall week, then crawls; at most 100.
    """
    if week < plan.start_week:
        return 0
    if plan.stall_week is not None:
        paced = min(week, plan.stall_week - 1) - plan.start_week + 1
        crawled = max(0, week - plan.stall_week + 1)
        return min(PERCENT, plan.pace_points * paced + plan.crawl_points * crawled)
    if week >= plan.ready_week:
        return PERCENT
    return PERCENT * (week - plan.start_week + 1) // (plan.ready_week - plan.start_week + 1)


def _status_of(pct: int) -> ReadinessStatus:
    if pct == 0:
        return ReadinessStatus.NOT_STARTED
    if pct == PERCENT:
        return ReadinessStatus.READY
    return ReadinessStatus.IN_PROGRESS


def _item_master_readiness(skus: Sequence[SkuPlan], week: int) -> tuple[int, ReadinessStatus]:
    """Floor of the cleansed share; Not started only while no SKU has started."""
    statuses = [cleansing_status(plan, week) for plan in skus]
    cleansed = statuses.count(CleansingStatus.CLEANSED)
    pct = PERCENT * cleansed // len(statuses) if statuses else 0
    if all(status is CleansingStatus.NOT_STARTED for status in statuses):
        return pct, ReadinessStatus.NOT_STARTED
    if pct == PERCENT:
        return pct, ReadinessStatus.READY
    return pct, ReadinessStatus.IN_PROGRESS


def pareto_skus(scenarios: Iterable[UatScenario]) -> tuple[str, ...]:
    """Return the fewest top primary blockers that block at least 80% of blocked scenarios.

    SKUs are ranked by the number of scenarios they are the primary blocker of (most
    first, ties by SKU ID) and taken in order until the cumulative count reaches 80% of
    blocked scenarios. Unblocked scenarios are ignored. Integer arithmetic only (G-8).

    Raises:
        ValueError: If no scenario is blocked, or a blocked scenario has no primary blocker.
    """
    counts: Counter[str] = Counter()
    for scenario in scenarios:
        if not scenario.blocking_sku_ids:
            continue
        if scenario.primary_blocking_sku_id is None:
            msg = f"{scenario.scenario_id} is blocked but has no primary blocking SKU"
            raise ValueError(msg)
        counts[scenario.primary_blocking_sku_id] += 1
    total = sum(counts.values())
    if total == 0:
        msg = "the Pareto set needs at least one blocked UAT scenario"
        raise ValueError(msg)
    chosen: list[str] = []
    covered = 0
    for sku_id, count in sorted(counts.items(), key=lambda pair: (-pair[1], pair[0])):
        chosen.append(sku_id)
        covered += count
        if covered * PERCENT >= total * PARETO_SHARE_PCT:
            break
    return tuple(chosen)


def follow_up_answer(scenarios: Iterable[UatScenario]) -> FollowUpAnswer:
    """Return the expected answer to the Follow-up question: the Pareto SKU set."""
    return FollowUpAnswer(question=FOLLOW_UP_QUESTION, pareto_sku_ids=pareto_skus(scenarios))
