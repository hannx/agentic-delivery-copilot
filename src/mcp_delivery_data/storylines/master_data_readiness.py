"""SL-2 Master Data readiness: only 6 of the 14 critical tables are Ready by week 6.

Six critical tables (not the Item Master) start in week 1 and are Ready by start+1. The
seven other non-Item-Master critical tables start in week 1, gain 33 points a week before
the start week, then only 3 a week. The Item Master stalls through SL-5. ASM-01 stays Open
in weeks 1-6 and is Invalidated from week 7, when UAT starts on incomplete data.
"""

from __future__ import annotations

import random
from collections.abc import Iterable
from dataclasses import dataclass, replace

from mcp_delivery_data.master_data import ITEM_MASTER_ID, TABLE_SPECS, TablePlan
from mcp_delivery_data.raid import CRITICAL_TABLES_ASSUMPTION_ID, AssumptionPlan

STORYLINE_ID = "SL-2"
NAME = "Master Data readiness: 6 of 14 critical tables"
START_WEEKS = (2, 3)
STALLED_TABLES = 7
"""Non-Item-Master critical tables that stall."""
PACE_POINTS = 33
CRAWL_POINTS = 3
"""Readiness points a stalled table gains each week before, and from, the start week."""
FIRST_WEEK = 1
INVALIDATED_WEEK = 7
"""UAT starts in week 7 on incomplete data, so ASM-01 is Invalidated from then on."""
UAT_MILESTONE_ID = "MS-04"


@dataclass(frozen=True)
class MasterDataReadiness:
    """Where SL-2 is planted: its start week and which critical tables stall or get Ready."""

    start_week: int
    stalled_table_ids: tuple[str, ...]
    ready_table_ids: tuple[str, ...]
    assumption_id: str = CRITICAL_TABLES_ASSUMPTION_ID
    milestone_id: str = UAT_MILESTONE_ID


def draw_master_data_readiness(rng: random.Random) -> MasterDataReadiness:
    """Draw the start week and the seven critical tables that stall."""
    start = rng.randint(*START_WEEKS)
    critical = [
        f"MD-{number:02d}"
        for number, (_name, _owner, is_critical) in enumerate(TABLE_SPECS, start=1)
        if is_critical and f"MD-{number:02d}" != ITEM_MASTER_ID
    ]
    stalled = sorted(rng.sample(critical, STALLED_TABLES))
    ready = sorted(set(critical) - set(stalled))
    return MasterDataReadiness(start, tuple(stalled), tuple(ready))


def plant_tables(tables: Iterable[TablePlan], plan: MasterDataReadiness) -> tuple[TablePlan, ...]:
    """Make the six tables Ready by start+1 and the seven others stall from the start week."""
    return tuple(_plant_table(table, plan) for table in tables)


def _plant_table(table: TablePlan, plan: MasterDataReadiness) -> TablePlan:
    if table.table_id in plan.ready_table_ids:
        return replace(table, start_week=FIRST_WEEK, ready_week=plan.start_week + 1)
    if table.table_id in plan.stalled_table_ids:
        return replace(
            table,
            start_week=FIRST_WEEK,
            stall_week=plan.start_week,
            pace_points=PACE_POINTS,
            crawl_points=CRAWL_POINTS,
        )
    return table


def plant_assumption(assumptions: Iterable[AssumptionPlan]) -> tuple[AssumptionPlan, ...]:
    """Keep ASM-01 Open until week 6 and Invalidated from week 7."""
    return tuple(
        replace(a, validated_week=None, invalidated_week=INVALIDATED_WEEK)
        if a.assumption_id == CRITICAL_TABLES_ASSUMPTION_ID
        else a
        for a in assumptions
    )
