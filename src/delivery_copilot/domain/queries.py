"""Deterministic Follow-up queries over one loaded week: rankings and aggregations (G-8, AD-5).

Pure functions, no I/O. A Follow-up answer gets its numbers only from these, through the
query session that registers each result as a fact; a model never computes them.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Collection, Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from delivery_contracts.context import Dependency, DependencyStatus, UatScenario
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.errors import CopilotError

PARETO_CUTOFF_PERCENT: Final = 80
"""The Pareto set covers at least this percentage of blocked UAT scenarios (UJ-1)."""

PERCENT: Final = 100


class QueryError(CopilotError):
    """A query cannot be answered from the week's data; the message is fixed, never source text."""


# --- SKUs ranked by blocked UAT scenarios ---


@dataclass(frozen=True)
class SkuRankRow:
    """One SKU in the ranking: the scenarios it is the primary blocker of and the running share."""

    sku_id: str
    scenario_ids: tuple[str, ...]
    cumulative_share: Decimal
    """Blocked scenarios covered by this SKU and every SKU above it, over all blocked ones."""
    in_pareto: bool

    @property
    def blocked_scenarios(self) -> int:
        """The number of scenarios this SKU is the primary blocker of."""
        return len(self.scenario_ids)


@dataclass(frozen=True)
class SkuRanking:
    """SKUs ranked by blocked UAT scenarios, with the Pareto set (fewest SKUs covering 80%)."""

    rows: tuple[SkuRankRow, ...]
    blocked_scenario_ids: tuple[str, ...]

    @property
    def total_blocked(self) -> int:
        """The number of blocked UAT scenarios."""
        return len(self.blocked_scenario_ids)

    @property
    def pareto_sku_ids(self) -> tuple[str, ...]:
        """The Pareto set, in rank order."""
        return tuple(row.sku_id for row in self.rows if row.in_pareto)

    @property
    def pareto_scenario_share(self) -> Decimal | None:
        """The share of blocked scenarios the Pareto set covers; None when nothing is blocked."""
        pareto = [row for row in self.rows if row.in_pareto]
        return pareto[-1].cumulative_share if pareto else None


def _primary_blockers(scenarios: Iterable[UatScenario]) -> dict[str, list[str]]:
    blocked: dict[str, list[str]] = defaultdict(list)
    for scenario in scenarios:
        if not scenario.blocking_sku_ids:
            continue
        if scenario.primary_blocking_sku_id is None:
            msg = f"UAT scenario {scenario.scenario_id} is blocked but has no primary blocking SKU"
            raise QueryError(msg)
        blocked[scenario.primary_blocking_sku_id].append(scenario.scenario_id)
    return blocked


def rank_skus_by_blocked_scenarios(scenarios: Iterable[UatScenario]) -> SkuRanking:
    """Rank SKUs by the blocked UAT scenarios they are the primary blocker of.

    Most scenarios first, ties by SKU ID. SKUs join the Pareto set in rank order until
    ``covered * 100 >= total * 80``, decided in integers. Unblocked scenarios are ignored.

    Raises:
        QueryError: If a blocked scenario has no primary blocking SKU.
    """
    blocked = _primary_blockers(scenarios)
    order = sorted(blocked.items(), key=lambda pair: (-len(pair[1]), pair[0]))
    total = sum(len(ids) for ids in blocked.values())
    rows: list[SkuRankRow] = []
    covered = 0
    reached = False
    for sku_id, scenario_ids in order:
        covered += len(scenario_ids)
        rows.append(
            SkuRankRow(
                sku_id=sku_id,
                scenario_ids=tuple(scenario_ids),
                cumulative_share=Decimal(covered) / Decimal(total),
                in_pareto=not reached,
            )
        )
        reached = reached or covered * PERCENT >= total * PARETO_CUTOFF_PERCENT
    return SkuRanking(
        rows=tuple(rows),
        blocked_scenario_ids=tuple(sorted(sid for ids in blocked.values() for sid in ids)),
    )


# --- hours by Work Item in a Workstream ---


@dataclass(frozen=True)
class WorkItemHours:
    """Hours logged on one Work Item up to the week, and its Estimate if it has one."""

    work_item_id: str
    logged_hours: Decimal
    estimate_hours: Decimal | None


@dataclass(frozen=True)
class WorkstreamHours:
    """Hours by Work Item in one Workstream, most hours first, and their total."""

    workstream_id: str
    rows: tuple[WorkItemHours, ...]

    @property
    def total_logged_hours(self) -> Decimal:
        """Hours logged on all the Workstream's Work Items up to the week."""
        return sum((row.logged_hours for row in self.rows), Decimal(0))


def hours_by_work_item(
    work_items: Iterable[WorkItem],
    workstream_id: str,
    *,
    week: int,
    known_workstream_ids: Collection[str],
) -> WorkstreamHours:
    """Sum the hours logged up to ``week`` on each Work Item of ``workstream_id``.

    Work Items are ordered by hours (most first), ties by Work Item ID.

    Raises:
        QueryError: If the Workstream has no Work Item and is not in ``known_workstream_ids``.
    """
    rows = [
        WorkItemHours(
            work_item_id=item.work_item_id,
            logged_hours=sum(
                (entry.hours for entry in item.logged_hours if entry.week <= week), Decimal(0)
            ),
            estimate_hours=item.estimate_hours,
        )
        for item in work_items
        if item.workstream_id == workstream_id
    ]
    if not rows and workstream_id not in known_workstream_ids:
        msg = f"unknown Workstream {workstream_id}"
        raise QueryError(msg)
    rows.sort(key=lambda row: (-row.logged_hours, row.work_item_id))
    return WorkstreamHours(workstream_id=workstream_id, rows=tuple(rows))


# --- Work Items linked to a Dependency ---


@dataclass(frozen=True)
class DependentWorkItem:
    """A Work Item linked to a Dependency, with its latest status."""

    work_item_id: str
    status: WorkItemStatus
    on_critical_path: bool


@dataclass(frozen=True)
class DependencyWorkItems:
    """A Dependency and the Work Items linked to it, by Work Item ID."""

    dependency_id: str
    status: DependencyStatus
    rows: tuple[DependentWorkItem, ...]
    missing_work_item_ids: tuple[str, ...]
    """Work Items the Dependency lists that are not in the week's Work Items."""

    @property
    def critical_count(self) -> int:
        """The number of its Work Items on the critical path."""
        return sum(1 for row in self.rows if row.on_critical_path)


def _work_items_of(dependency: Dependency, work_items: Iterable[WorkItem]) -> DependencyWorkItems:
    by_id = {item.work_item_id: item for item in work_items}
    linked = set(dependency.work_item_ids) | {
        item.work_item_id
        for item in by_id.values()
        if dependency.dependency_id in item.dependency_ids
    }
    rows = tuple(
        DependentWorkItem(
            work_item_id=identifier,
            status=by_id[identifier].status_history[-1].status,
            on_critical_path=by_id[identifier].on_critical_path,
        )
        for identifier in sorted(linked)
        if identifier in by_id
    )
    return DependencyWorkItems(
        dependency_id=dependency.dependency_id,
        status=dependency.status,
        rows=rows,
        missing_work_item_ids=tuple(sorted(linked - by_id.keys())),
    )


def work_items_blocked_by_dependency(
    dependencies: Iterable[Dependency],
    work_items: Iterable[WorkItem],
    dependency_id: str | None,
) -> tuple[DependencyWorkItems, ...]:
    """Return the Work Items linked to a Dependency, or to every Blocked one when no ID is given.

    A Work Item is linked when the Dependency lists it or it lists the Dependency; it is
    returned whatever its status (Done included).

    Raises:
        QueryError: If ``dependency_id`` is given and no such Dependency is in the data.
    """
    items = tuple(work_items)
    if dependency_id is None:
        chosen = [dep for dep in dependencies if dep.status is DependencyStatus.BLOCKED]
    else:
        chosen = [dep for dep in dependencies if dep.dependency_id == dependency_id]
        if not chosen:
            msg = f"unknown Dependency {dependency_id}"
            raise QueryError(msg)
    chosen.sort(key=lambda dep: dep.dependency_id)
    return tuple(_work_items_of(dependency, items) for dependency in chosen)
