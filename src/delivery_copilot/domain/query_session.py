"""A query session: runs Follow-up queries on one week and registers their numbers (AD-5, G-8).

Each query reads the loaded week, computes with the pure functions in ``domain/queries.py``,
registers every number as a fact in the run's Fact Registry (with source references) and
returns a structured result in which every number is a :class:`FactValue`: the fact ID and
the value text from ``format_value``, the one place a value is rounded. Running a query again
reuses the facts it registered before.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from decimal import Decimal
from typing import Final

from delivery_contracts.base import ContractModel
from delivery_contracts.context import Dependency, DependencyStatus, Sku, UatScenario
from delivery_contracts.facts import (
    Fact,
    FactRegistry,
    FactRegistryError,
    FactUnit,
    SourceReference,
    fact_id,
)
from delivery_contracts.program import Workstream
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.facts import format_value
from delivery_copilot.domain.queries import (
    DependencyWorkItems,
    QueryError,
    SkuRanking,
    SkuRankRow,
    hours_by_work_item,
    rank_skus_by_blocked_scenarios,
    work_items_blocked_by_dependency,
)
from delivery_copilot.domain.runs import WeekSnapshot

PROGRAM: Final = "program"
SKU: Final = "sku"
WORK_ITEM: Final = "work_item"
WORKSTREAM: Final = "workstream"
DEPENDENCY: Final = "dependency"


class FactValue(ContractModel):
    """A number in a query result: the registered fact and its value as shown."""

    fact_id: str
    text: str


class SkuRankingRow(ContractModel):
    """One ranked SKU: its blocked scenarios, the cumulative share and Pareto membership."""

    sku_id: str
    blocked_scenarios: FactValue
    cumulative_share: FactValue
    in_pareto: bool


class SkuRankingResult(ContractModel):
    """SKUs ranked by the UAT scenarios they are primary blocker of, with the Pareto set."""

    blocked_scenarios: FactValue
    sku_count: FactValue
    rows: tuple[SkuRankingRow, ...]
    pareto_sku_ids: tuple[str, ...]
    pareto_sku_count: FactValue
    pareto_sku_share: FactValue | None
    """Pareto SKUs over all SKUs; None when nothing is blocked or there are no SKUs."""
    pareto_scenario_share: FactValue | None
    """Blocked scenarios the Pareto set covers; None when nothing is blocked."""


class WorkItemHoursRow(ContractModel):
    """Hours logged on one Work Item up to the week, and its Estimate if it has one."""

    work_item_id: str
    logged_hours: FactValue
    estimate_hours: FactValue | None


class WorkstreamHoursResult(ContractModel):
    """Hours by Work Item in one Workstream, most first, and their total."""

    workstream_id: str
    logged_hours: FactValue
    work_items: tuple[WorkItemHoursRow, ...]


class DependentWorkItemRow(ContractModel):
    """A Work Item linked to a Dependency, with its latest status."""

    work_item_id: str
    status: WorkItemStatus
    on_critical_path: bool


class DependencyResult(ContractModel):
    """A Dependency, the Work Items linked to it and how many are on the critical path."""

    dependency_id: str
    status: DependencyStatus
    work_items: tuple[DependentWorkItemRow, ...]
    missing_work_item_ids: tuple[str, ...]
    """Work Items the Dependency lists that are not in the week's data."""
    work_item_count: FactValue
    critical_work_item_count: FactValue


class DependencyQueryResult(ContractModel):
    """The Dependencies asked about, by ID."""

    dependencies: tuple[DependencyResult, ...]


def _fact(
    identifier: str,
    value: Decimal,
    unit: FactUnit,
    *sources: SourceReference,
    derived_from: tuple[str, ...] = (),
) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": value,
            "unit": unit,
            "sources": sources,
            "derived_from": derived_from,
        }
    )


def _shown(fact: Fact) -> FactValue:
    return FactValue(fact_id=fact.fact_id, text=format_value(fact.value, fact.unit, None).text)


def _count(identifier: str, value: int, *sources: SourceReference) -> Fact:
    return _fact(identifier, Decimal(value), FactUnit.COUNT, *sources)


def _check_unique_slugs(kind: str, namespace: str, scope: str, ids: Iterable[str]) -> None:
    seen: dict[str, str] = {}
    for identifier in ids:
        try:
            slug = fact_id(namespace, scope, identifier)
        except ValueError:
            msg = f"{kind} ID {identifier} has no letters or digits to name a fact"
            raise QueryError(msg) from None
        if slug in seen and seen[slug] != identifier:
            msg = f"{kind} {seen[slug]} and {identifier} give the same fact ID"
            raise QueryError(msg)
        seen[slug] = identifier


class QuerySession:
    """Runs Follow-up queries on one loaded week and registers their numbers as facts."""

    def __init__(self, snapshot: WeekSnapshot, registry: FactRegistry) -> None:
        """Bind the session to the week and to the run's Fact Registry."""
        self._snapshot = snapshot
        self._registry = registry

    def _records[M: ContractModel](self, dataset: str, model: type[M]) -> tuple[M, ...]:
        result = self._snapshot.datasets.get(dataset)
        if result is None:
            msg = f"dataset {dataset} did not load"
            raise QueryError(msg)
        return tuple(record for record in result.valid if isinstance(record, model))

    def _register(self, facts: Sequence[Fact]) -> None:
        """Register ``facts``, reusing any already registered unchanged; all or nothing.

        Each ID is added once; nothing is added unless every fact can be.

        Raises:
            FactRegistryError: If a fact ID is registered, or given twice in ``facts``, with
                another value, unit or sources.
        """
        batch: dict[str, Fact] = {}
        for fact in facts:
            known = batch.get(fact.fact_id)
            if known is None and fact.fact_id in self._registry:
                known = self._registry.get(fact.fact_id)
            if known is not None and known != fact:
                msg = f"fact {fact.fact_id} is already registered with another value or sources"
                raise FactRegistryError(msg)
            batch.setdefault(fact.fact_id, fact)
        for identifier, fact in batch.items():
            if identifier not in self._registry:
                self._registry.add(fact)

    # --- SKUs ranked by blocked UAT scenarios ---

    def rank_skus_by_blocked_uat_scenarios(self) -> SkuRankingResult:
        """Rank SKUs by the blocked UAT scenarios they are primary blocker of (UJ-1).

        Raises:
            QueryError: If UAT scenarios or SKUs did not load, a blocked scenario has no
                primary blocker, or two SKU IDs give one fact ID.
        """
        ranking = rank_skus_by_blocked_scenarios(self._records("uat_scenarios", UatScenario))
        sku_ids = {sku.sku_id for sku in self._records("skus", Sku)}
        sku_total = len(sku_ids)
        _check_unique_slugs("SKUs", "sku_blocked_scenarios", SKU, (r.sku_id for r in ranking.rows))
        blocked = SourceReference(dataset="uat_scenarios", record_ids=ranking.blocked_scenario_ids)
        pareto_ids = tuple(sorted(s for r in ranking.rows if r.in_pareto for s in r.scenario_ids))
        pareto = SourceReference(dataset="uat_scenarios", record_ids=pareto_ids)
        skus = SourceReference(dataset="skus")
        totals = (
            _count(fact_id("uat_blocked_scenarios", PROGRAM), ranking.total_blocked, blocked),
            _count(fact_id("sku_count", PROGRAM), sku_total, skus),
            _count(fact_id("pareto_sku_count", PROGRAM), len(ranking.pareto_sku_ids), pareto),
        )
        rows = self._ranking_rows(ranking, blocked, totals[0].fact_id)
        scenario_share = sku_share = None
        if ranking.pareto_scenario_share is not None:
            scenario_share = _fact(
                fact_id("pareto_scenario_share", PROGRAM),
                ranking.pareto_scenario_share,
                FactUnit.PERCENT,
                blocked,
                derived_from=(
                    totals[0].fact_id,
                    *(count.fact_id for row, count, _ in rows if row.in_pareto),
                ),
            )
            if set(ranking.pareto_sku_ids) <= sku_ids:  # a Pareto SKU that did not load: undefined
                share = Decimal(len(ranking.pareto_sku_ids)) / Decimal(sku_total)
                sku_share = _fact(
                    fact_id("pareto_sku_share", PROGRAM),
                    share,
                    FactUnit.PERCENT,
                    pareto,
                    skus,
                    derived_from=(totals[2].fact_id, totals[1].fact_id),
                )
        shares = tuple(fact for fact in (sku_share, scenario_share) if fact is not None)
        self._register([*totals, *(fact for row in rows for fact in row[1:]), *shares])
        return SkuRankingResult(
            blocked_scenarios=_shown(totals[0]),
            sku_count=_shown(totals[1]),
            rows=tuple(
                SkuRankingRow(
                    sku_id=row.sku_id,
                    blocked_scenarios=_shown(count),
                    cumulative_share=_shown(cumulative),
                    in_pareto=row.in_pareto,
                )
                for row, count, cumulative in rows
            ),
            pareto_sku_ids=ranking.pareto_sku_ids,
            pareto_sku_count=_shown(totals[2]),
            pareto_sku_share=None if sku_share is None else _shown(sku_share),
            pareto_scenario_share=None if scenario_share is None else _shown(scenario_share),
        )

    @staticmethod
    def _ranking_rows(
        ranking: SkuRanking, blocked: SourceReference, total_id: str
    ) -> list[tuple[SkuRankRow, Fact, Fact]]:
        rows: list[tuple[SkuRankRow, Fact, Fact]] = []
        counts: list[str] = []
        for row in ranking.rows:
            count = _count(
                fact_id("sku_blocked_scenarios", SKU, row.sku_id),
                row.blocked_scenarios,
                SourceReference(dataset="uat_scenarios", record_ids=row.scenario_ids),
            )
            counts.append(count.fact_id)
            cumulative = _fact(
                fact_id("sku_cumulative_share", SKU, row.sku_id),
                row.cumulative_share,
                FactUnit.PERCENT,
                blocked,
                derived_from=(total_id, *counts),
            )
            rows.append((row, count, cumulative))
        return rows

    # --- hours by Work Item in a Workstream ---

    def hours_by_work_item(self, workstream_id: str) -> WorkstreamHoursResult:
        """Sum the hours logged up to the week on each Work Item of a Workstream.

        Raises:
            QueryError: If Work Items did not load, the Workstream is unknown, or two Work
                Item IDs give one fact ID.
        """
        work_items = self._records("work_items", WorkItem)
        _check_unique_slugs("Workstream", "workstream_logged_hours", WORKSTREAM, (workstream_id,))
        known = self._snapshot.datasets.get("workstreams")
        known_ids = (
            ()
            if known is None
            else tuple(ws.workstream_id for ws in known.valid if isinstance(ws, Workstream))
        )
        hours = hours_by_work_item(
            work_items, workstream_id, week=self._snapshot.week, known_workstream_ids=known_ids
        )
        _check_unique_slugs(
            "Work Items", "work_item_logged_hours", WORK_ITEM, (r.work_item_id for r in hours.rows)
        )

        def source(*ids: str) -> SourceReference:
            return SourceReference(
                dataset="work_items", record_ids=ids, workstream_id=workstream_id
            )

        total = _fact(
            fact_id("workstream_logged_hours", WORKSTREAM, workstream_id),
            hours.total_logged_hours,
            FactUnit.HOURS,
            source(*sorted(row.work_item_id for row in hours.rows)),
        )
        rows = [
            (
                row.work_item_id,
                _fact(
                    fact_id("work_item_logged_hours", WORK_ITEM, row.work_item_id),
                    row.logged_hours,
                    FactUnit.HOURS,
                    source(row.work_item_id),
                ),
                None
                if row.estimate_hours is None
                else _fact(
                    fact_id("work_item_estimate_hours", WORK_ITEM, row.work_item_id),
                    row.estimate_hours,
                    FactUnit.HOURS,
                    source(row.work_item_id),
                ),
            )
            for row in hours.rows
        ]
        self._register([total, *(fact for row in rows for fact in row[1:] if fact is not None)])
        return WorkstreamHoursResult(
            workstream_id=workstream_id,
            logged_hours=_shown(total),
            work_items=tuple(
                WorkItemHoursRow(
                    work_item_id=identifier,
                    logged_hours=_shown(logged),
                    estimate_hours=None if estimate is None else _shown(estimate),
                )
                for identifier, logged, estimate in rows
            ),
        )

    # --- Work Items linked to a Dependency ---

    def work_items_blocked_by_dependency(self, dependency_id: str | None) -> DependencyQueryResult:
        """List the Work Items linked to a Dependency, or to every Blocked one if no ID is given.

        Each Work Item comes with its latest status, whatever it is (Done included).

        Raises:
            QueryError: If Dependencies or Work Items did not load, the Dependency is unknown,
                or two Dependency IDs give one fact ID.
        """
        found = work_items_blocked_by_dependency(
            self._records("dependencies", Dependency),
            self._records("work_items", WorkItem),
            dependency_id,
        )
        _check_unique_slugs(
            "Dependencies", "dependency_work_items", DEPENDENCY, (d.dependency_id for d in found)
        )
        built = [(dependency, *_dependency_facts(dependency)) for dependency in found]
        self._register([fact for _, count, critical in built for fact in (count, critical)])
        return DependencyQueryResult(
            dependencies=tuple(
                DependencyResult(
                    dependency_id=dependency.dependency_id,
                    status=dependency.status,
                    work_items=tuple(
                        DependentWorkItemRow(
                            work_item_id=row.work_item_id,
                            status=row.status,
                            on_critical_path=row.on_critical_path,
                        )
                        for row in dependency.rows
                    ),
                    missing_work_item_ids=dependency.missing_work_item_ids,
                    work_item_count=_shown(count),
                    critical_work_item_count=_shown(critical),
                )
                for dependency, count, critical in built
            )
        )


def _dependency_facts(dependency: DependencyWorkItems) -> tuple[Fact, Fact]:
    own = SourceReference(dataset="dependencies", record_ids=(dependency.dependency_id,))

    def sources(ids: tuple[str, ...]) -> tuple[SourceReference, ...]:
        return (own, SourceReference(dataset="work_items", record_ids=ids)) if ids else (own,)

    all_ids = tuple(row.work_item_id for row in dependency.rows)
    critical_ids = tuple(row.work_item_id for row in dependency.rows if row.on_critical_path)
    return (
        _count(
            fact_id("dependency_work_items", DEPENDENCY, dependency.dependency_id),
            len(all_ids),
            *sources(all_ids),
        ),
        _count(
            fact_id("dependency_critical_work_items", DEPENDENCY, dependency.dependency_id),
            len(critical_ids),
            *sources(critical_ids),
        ),
    )
