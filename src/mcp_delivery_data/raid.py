"""Assumptions and Dependencies: planned once from the Program, rendered per week.

In the baseline, Assumptions go from Open to Validated and Dependencies from Open to Resolved
by the week they are needed. ASM-01 (all 14 critical Master Data tables ready before UAT) is
validated in the first week all of them are Ready. Storylines (Story 1.6) plant an
Invalidated Assumption (``invalidated_week``) and a Blocked Dependency (``blocked_week``).
"""

from __future__ import annotations

import random
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date

from delivery_contracts.context import (
    Assumption,
    AssumptionStatus,
    AssumptionWeekStatus,
    Dependency,
    DependencyProviderType,
    DependencyStatus,
)
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.milestones import MilestonePlan
from mcp_delivery_data.structure import PROGRAM_WEEKS
from mcp_delivery_data.work_items import WorkItemPlan, is_known

CRITICAL_TABLES_ASSUMPTION_ID = "ASM-01"
"""The Assumption that all 14 critical Master Data tables are ready before UAT starts."""

ASSUMPTION_SPECS: tuple[tuple[str, str], ...] = (
    (
        "All 14 critical Master Data tables are ready for migration before UAT starts",
        "Data Migration Specialist",
    ),
    ("Key users are released for UAT at least three days a week", "UAT Coordinator"),
    ("The legacy system freeze is agreed before the cutover rehearsal", "Workstream Lead"),
    ("Standard ERP processes cover the period-end close without custom code", "Process Owner"),
    ("The client test environment is available from week 3", "Platform Engineer"),
    (
        "Supplier portal API specifications do not change after design sign-off",
        "Integration Architect",
    ),
    ("The client data team can cleanse the Item Master SKUs", "Data Analyst"),
    ("Test data volumes match production for performance testing", "Test Lead"),
)
"""Description and owner role of the eight Assumptions, in ID order."""

VALIDATED_WEEKS = (2, 9)
"""Range (inclusive) of the week a baseline Assumption is validated."""


@dataclass(frozen=True)
class _DependencySpec:
    description: str
    owner_role: str
    provider_type: DependencyProviderType
    workstream_id: str
    """Workstream whose week-1 Work Items depend on it."""


DEPENDENCY_SPECS: tuple[_DependencySpec, ...] = (
    _DependencySpec(
        "Client provides the cleansed legacy item data extract",
        "Data Migration Specialist",
        DependencyProviderType.CLIENT,
        "WS-INT",
    ),
    _DependencySpec(
        "Bank provides test bank statement files",
        "Integration Developer",
        DependencyProviderType.THIRD_PARTY,
        "WS-INT",
    ),
    _DependencySpec(
        "Client signs off the chart of accounts design",
        "Process Owner",
        DependencyProviderType.CLIENT,
        "WS-FIN",
    ),
    _DependencySpec(
        "Integrations delivers the supplier master interface to Supply Chain",
        "Integration Architect",
        DependencyProviderType.WORKSTREAM,
        "WS-SCM",
    ),
    _DependencySpec(
        "Tax engine vendor provides sandbox access",
        "Integration Developer",
        DependencyProviderType.THIRD_PARTY,
        "WS-FIN",
    ),
    _DependencySpec(
        "Client nominates the UAT key users",
        "UAT Coordinator",
        DependencyProviderType.CLIENT,
        "WS-TST",
    ),
    _DependencySpec(
        "Finance delivers the period-end close configuration for test scripts",
        "Workstream Lead",
        DependencyProviderType.WORKSTREAM,
        "WS-TST",
    ),
    _DependencySpec(
        "Scanner hardware supplier ships the test devices",
        "Platform Engineer",
        DependencyProviderType.THIRD_PARTY,
        "WS-SCM",
    ),
    _DependencySpec(
        "Client IT opens firewall rules for the event bus",
        "Platform Engineer",
        DependencyProviderType.CLIENT,
        "WS-INT",
    ),
    _DependencySpec(
        "Supply Chain delivers the warehouse bin layout for the migration load",
        "Data Analyst",
        DependencyProviderType.WORKSTREAM,
        "WS-SCM",
    ),
)
"""The ten Dependencies, in ID order."""

NEEDED_WEEKS = (2, PROGRAM_WEEKS)
"""Range (inclusive) of the week whose Friday a Dependency is needed by."""
RESOLVE_LEAD_WEEKS = 2
"""A baseline Dependency is resolved at most this many weeks before it is needed."""
LINKED_WORK_ITEMS = (1, 2)
"""Range (inclusive) of week-1 Work Items a Dependency names."""


@dataclass(frozen=True)
class AssumptionPlan:
    """An Assumption and the week it is validated or invalidated (``None``: it stays Open)."""

    assumption_id: str
    description: str
    owner_role: str
    validated_week: int | None
    invalidated_week: int | None = None


@dataclass(frozen=True)
class DependencyPlan:
    """A Dependency, the week it is resolved and what it is linked to."""

    dependency_id: str
    description: str
    owner_role: str
    provider_type: DependencyProviderType
    needed_by: date
    resolved_week: int
    work_item_ids: tuple[str, ...]
    milestone_id: str | None
    blocked_week: int | None = None
    """Week from which it is Blocked until resolved (``None``: never Blocked)."""


def plan_assumptions(
    rng: random.Random, critical_ready_week: int | None
) -> tuple[AssumptionPlan, ...]:
    """Plan the eight Assumptions with the week each is validated.

    The critical-tables Assumption is validated in ``critical_ready_week``, the first week all
    critical tables are Ready (``None``: it stays Open); the others in a seeded week.
    """
    plans: list[AssumptionPlan] = []
    for number, (description, owner_role) in enumerate(ASSUMPTION_SPECS, start=1):
        assumption_id = f"ASM-{number:02d}"
        validated = (
            critical_ready_week
            if assumption_id == CRITICAL_TABLES_ASSUMPTION_ID
            else rng.randint(*VALIDATED_WEEKS)
        )
        plans.append(AssumptionPlan(assumption_id, description, owner_role, validated))
    return tuple(plans)


def render_assumption(plan: AssumptionPlan, week: int) -> Assumption:
    """Return the Assumption with its status for each of weeks 1..``week``."""
    history = tuple(
        AssumptionWeekStatus(week=n, status=_assumption_status(plan, n)) for n in range(1, week + 1)
    )
    return Assumption(
        assumption_id=plan.assumption_id,
        description=plan.description,
        owner_role=plan.owner_role,
        status_by_week=history,
    )


def _assumption_status(plan: AssumptionPlan, week: int) -> AssumptionStatus:
    if plan.invalidated_week is not None and week >= plan.invalidated_week:
        return AssumptionStatus.INVALIDATED
    if plan.validated_week is not None and week >= plan.validated_week:
        return AssumptionStatus.VALIDATED
    return AssumptionStatus.OPEN


def plan_dependencies(
    calendar: ProgramCalendar,
    work_item_plans: Iterable[WorkItemPlan],
    milestone_plans: Sequence[MilestonePlan],
    rng: random.Random,
) -> tuple[DependencyPlan, ...]:
    """Plan the ten Dependencies, each naming week-1 Work Items of its Workstream."""
    week_one = sorted(
        (plan for plan in work_item_plans if is_known(plan, 1)),
        key=lambda plan: plan.work_item_id,
    )
    plans: list[DependencyPlan] = []
    for number, spec in enumerate(DEPENDENCY_SPECS, start=1):
        needed_week = rng.randint(*NEEDED_WEEKS)
        resolved_week = rng.randint(max(1, needed_week - RESOLVE_LEAD_WEEKS), needed_week)
        candidates = [p.work_item_id for p in week_one if p.workstream_id == spec.workstream_id]
        linked = rng.sample(candidates, rng.randint(*LINKED_WORK_ITEMS))
        needed_by = calendar.friday(needed_week)
        plans.append(
            DependencyPlan(
                dependency_id=f"DEP-{number:02d}",
                description=spec.description,
                owner_role=spec.owner_role,
                provider_type=spec.provider_type,
                needed_by=needed_by,
                resolved_week=resolved_week,
                work_item_ids=tuple(sorted(linked)),
                milestone_id=milestone_for(needed_by, milestone_plans),
            )
        )
    return tuple(plans)


def milestone_for(needed_by: date, milestone_plans: Iterable[MilestonePlan]) -> str | None:
    """Return the first Milestone whose baseline date is on or after ``needed_by``."""
    later = sorted(
        (m for m in milestone_plans if m.baseline_date >= needed_by),
        key=lambda m: m.baseline_date,
    )
    return later[0].milestone_id if later else None


def render_dependency(plan: DependencyPlan, week: int) -> Dependency:
    """Return the Dependency with its status at the end of ``week``."""
    status = DependencyStatus.OPEN
    if week >= plan.resolved_week:
        status = DependencyStatus.RESOLVED
    elif plan.blocked_week is not None and week >= plan.blocked_week:
        status = DependencyStatus.BLOCKED
    return Dependency(
        dependency_id=plan.dependency_id,
        description=plan.description,
        owner_role=plan.owner_role,
        provider_type=plan.provider_type,
        needed_by=plan.needed_by,
        status=status,
        work_item_ids=plan.work_item_ids,
        milestone_id=plan.milestone_id,
    )
