"""Program context data: Master Data, SKUs, the UAT map, Assumptions and Dependencies.

:func:`plan_context` draws everything once from the injected random source; it must run
after the Program structure and Work Items are planned, so their draws stay unchanged.
:func:`render_context` returns one week's view. The Follow-up answer is kept on the plan for
the answer-key writer and is never part of a snapshot.
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from pydantic import BaseModel

from delivery_contracts.answer_key import FollowUpAnswer
from delivery_contracts.context import (
    Assumption,
    Dependency,
    MasterDataTable,
    Sku,
    UatScenario,
)
from delivery_contracts.work_items import WorkItem
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.master_data import (
    SkuPlan,
    TablePlan,
    critical_ready_week,
    follow_up_answer,
    plan_skus,
    plan_tables,
    plan_uat,
    render_skus,
    render_tables,
)
from mcp_delivery_data.milestones import MilestonePlan
from mcp_delivery_data.raid import (
    AssumptionPlan,
    DependencyPlan,
    plan_assumptions,
    plan_dependencies,
    render_assumption,
    render_dependency,
)
from mcp_delivery_data.structure import ProgramStructure
from mcp_delivery_data.work_items import WorkItemPlan

CONTEXT_FILES = ("master_data_tables", "skus", "uat_scenarios", "assumptions", "dependencies")
"""Context file names (without ``.json``) written into every week folder."""


class UnknownOwnerRoleError(ValueError):
    """A context record names an owner role nobody in the Program holds."""


@dataclass(frozen=True)
class ContextPlan:
    """All context data of a Program, from which each week's view is rendered."""

    tables: tuple[TablePlan, ...]
    skus: tuple[SkuPlan, ...]
    uat_scenarios: tuple[UatScenario, ...]
    assumptions: tuple[AssumptionPlan, ...]
    dependencies: tuple[DependencyPlan, ...]
    follow_up: FollowUpAnswer
    """Expected Follow-up answer; for the answer key only, never written to the data folder."""


@dataclass(frozen=True)
class ContextSnapshot:
    """Context data as known at the end of one week, records sorted by ID."""

    master_data_tables: tuple[MasterDataTable, ...]
    skus: tuple[Sku, ...]
    uat_scenarios: tuple[UatScenario, ...]
    assumptions: tuple[Assumption, ...]
    dependencies: tuple[Dependency, ...]

    def files(self) -> dict[str, tuple[BaseModel, ...]]:
        """Return each context file name with its records."""
        return {
            "master_data_tables": self.master_data_tables,
            "skus": self.skus,
            "uat_scenarios": self.uat_scenarios,
            "assumptions": self.assumptions,
            "dependencies": self.dependencies,
        }


def plan_context(
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    work_item_plans: Iterable[WorkItemPlan],
    milestone_plans: Sequence[MilestonePlan],
    rng: random.Random,
) -> ContextPlan:
    """Plan the Program's context data from a seeded random source.

    Raises:
        UnknownOwnerRoleError: If an owner role is held by nobody in the Program.
    """
    tables = plan_tables(rng)
    skus = plan_skus(rng)
    scenarios = plan_uat(tuple(sku.sku_id for sku in skus), rng)
    assumptions = plan_assumptions(rng, critical_ready_week(tables, skus))
    dependencies = plan_dependencies(calendar, work_item_plans, milestone_plans, rng)
    roles = {person.role for person in structure.people}
    owners = {
        *(t.owner_role for t in tables),
        *(a.owner_role for a in assumptions),
        *(d.owner_role for d in dependencies),
    }
    if missing := sorted(owners - roles):
        msg = f"owner roles not held by anyone in the Program: {', '.join(missing)}"
        raise UnknownOwnerRoleError(msg)
    return ContextPlan(
        tables=tables,
        skus=skus,
        uat_scenarios=scenarios,
        assumptions=assumptions,
        dependencies=dependencies,
        follow_up=follow_up_answer(scenarios),
    )


def render_context(plan: ContextPlan, week: int) -> ContextSnapshot:
    """Return the context data as known at the end of ``week``."""
    return ContextSnapshot(
        master_data_tables=render_tables(plan.tables, plan.skus, week),
        skus=render_skus(plan.skus, week),
        uat_scenarios=tuple(sorted(plan.uat_scenarios, key=lambda s: s.scenario_id)),
        assumptions=tuple(
            sorted(
                (render_assumption(a, week) for a in plan.assumptions),
                key=lambda a: a.assumption_id,
            )
        ),
        dependencies=tuple(
            sorted(
                (render_dependency(d, week) for d in plan.dependencies),
                key=lambda d: d.dependency_id,
            )
        ),
    )


def link_dependencies(
    work_items: Iterable[WorkItem], dependencies: Iterable[Dependency]
) -> tuple[WorkItem, ...]:
    """Set each Work Item's ``dependency_ids`` to the Dependencies that name it, sorted."""
    naming: dict[str, list[str]] = {}
    for dependency in dependencies:
        for work_item_id in dependency.work_item_ids:
            naming.setdefault(work_item_id, []).append(dependency.dependency_id)
    return tuple(
        item.model_copy(update={"dependency_ids": tuple(sorted(naming.get(item.work_item_id, ())))})
        for item in work_items
    )
