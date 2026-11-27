"""Seeded storylines (FR-6) and FR-2 data defects, planted into a generated Program.

The owner-approved scripts in ``docs/storylines/phase-1-storyline-scripts.md`` are the
specification. Planting runs in three steps, so every random draw keeps its place:

1. :func:`plant_storylines`, after the Work Items are planned and before finance: draws every
   storyline's parameters and changes or adds Work Items.
2. :func:`book_overtime`, once the rate card is drawn: sizes SL-1's overtime (no draws).
3. :func:`plant_context`, after the context data is planned: Master Data tables, SKUs,
   ASM-01 and DEP-01 (no draws).

The returned :class:`StorylinePlan` (weeks, IDs, roles) is also read by Story 1.7.
"""

from __future__ import annotations

import random
from collections.abc import Sequence
from dataclasses import dataclass, replace

from delivery_contracts.finance import RateCardEntry
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.context_data import ContextPlan
from mcp_delivery_data.storylines.bank_gateway import BankGateway, plant_bank_gateway, size_overtime
from mcp_delivery_data.storylines.defects import PlantedDefects, plant_defects
from mcp_delivery_data.storylines.editing import PlanBook, StorylinePlantingError
from mcp_delivery_data.storylines.finance_bugs import (
    FinanceBugs,
    draw_start,
    plant_finance_bugs,
    retype_background_bugs,
)
from mcp_delivery_data.storylines.item_master import (
    ItemMasterRisk,
    plant_dependency,
    plant_load_item,
    plant_skus,
    stalled_skus,
)
from mcp_delivery_data.storylines.master_data_readiness import (
    MasterDataReadiness,
    draw_master_data_readiness,
    plant_assumption,
    plant_tables,
)
from mcp_delivery_data.storylines.scope_creep import ScopeCreep, plant_scope_creep
from mcp_delivery_data.storylines.tax_api import TaxApi, plant_tax_api
from mcp_delivery_data.structure import ProgramStructure
from mcp_delivery_data.work_items import WorkItemPlan

__all__ = [
    "BankGateway",
    "FinanceBugs",
    "ItemMasterRisk",
    "MasterDataReadiness",
    "PlantedDefects",
    "ScopeCreep",
    "StorylinePlan",
    "StorylinePlantingError",
    "TaxApi",
    "book_overtime",
    "plant_context",
    "plant_storylines",
]


@dataclass(frozen=True)
class StorylinePlan:
    """Where each storyline and defect was planted, with the Work Item plans after planting.

    ``touched_ids`` are the original IDs (before renumbering) of every planned Work Item a
    storyline or defect changed or removed; ``id_map`` maps each original or temporary ID to
    its final ID.
    """

    work_item_plans: tuple[WorkItemPlan, ...]
    bank_gateway: BankGateway
    master_data: MasterDataReadiness
    scope_creep: ScopeCreep
    finance_bugs: FinanceBugs
    item_master: ItemMasterRisk
    tax_api: TaxApi
    defects: PlantedDefects
    touched_ids: frozenset[str]
    id_map: dict[str, str]

    def work_item_ids(self, storyline_id: str) -> frozenset[str]:
        """Return the Work Items that belong to a storyline."""
        return {
            "SL-1": frozenset(self.bank_gateway.work_item_ids),
            "SL-2": frozenset(),
            "SL-3": frozenset({self.scope_creep.work_item_id}),
            "SL-4": frozenset((*self.finance_bugs.cosmetic_ids, *self.finance_bugs.real_ids)),
            "SL-5": frozenset({self.item_master.load_work_item_id}),
            "SL-6": frozenset({self.tax_api.work_item_id}),
        }[storyline_id]


def plant_storylines(
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    plans: Sequence[WorkItemPlan],
    rng: random.Random,
) -> StorylinePlan:
    """Draw and plant the six storylines and the Work Item defects, then renumber."""
    book = PlanBook(plans)
    used: set[str] = set()
    bank = plant_bank_gateway(book, rng, used)
    master_data = draw_master_data_readiness(rng)
    scope = plant_scope_creep(book, calendar, rng, used)
    bugs = plant_finance_bugs(book, structure, calendar, rng, used, start=draw_start(rng))
    item_master = plant_load_item(book, structure, calendar, rng, used)
    tax = plant_tax_api(book, calendar, rng, used)
    defects = plant_defects(book, structure, calendar, rng, used)
    retype_background_bugs(book, bugs, used)
    final, id_map = book.finish()
    return StorylinePlan(
        work_item_plans=final,
        bank_gateway=bank.remap(id_map),
        master_data=master_data,
        scope_creep=scope.remap(id_map),
        finance_bugs=bugs.remap(id_map),
        item_master=item_master.remap(id_map),
        tax_api=tax.remap(id_map),
        defects=defects.remap(id_map),
        touched_ids=book.touched_ids,
        id_map=id_map,
    )


def book_overtime(
    plan: StorylinePlan,
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    rate_card: tuple[RateCardEntry, ...],
) -> StorylinePlan:
    """Add SL-1's overtime, sized against the drawn rate card."""
    plans = size_overtime(plan.work_item_plans, plan.bank_gateway, structure, calendar, rate_card)
    return replace(plan, work_item_plans=plans)


def plant_context(
    context: ContextPlan, plan: StorylinePlan, calendar: ProgramCalendar
) -> ContextPlan:
    """Plant SL-2 (tables, ASM-01) and SL-5 (stalled SKUs, blocked DEP-01) in the context."""
    item_master = plan.item_master
    stalled = stalled_skus(
        context.skus,
        context.uat_scenarios,
        context.follow_up.pareto_sku_ids,
        item_master.start_week,
    )
    return replace(
        context,
        tables=plant_tables(context.tables, plan.master_data),
        skus=plant_skus(context.skus, stalled, item_master.start_week),
        assumptions=plant_assumption(context.assumptions),
        dependencies=plant_dependency(context.dependencies, item_master, calendar),
    )
