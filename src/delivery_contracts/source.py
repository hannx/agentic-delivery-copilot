"""Source interface: the read operations on Program data and the datasets each returns.

Every consumer reads the Program through these operations only (FR-8, NFR-1, AD-3). The
synthetic MCP server implements them as tools; later sources (Jira, GitHub) and the
``SourcePort`` adapter use the same operation and dataset names. There is no write operation.

``list_programs`` takes no arguments. Every other operation takes a Program ID and a week and
returns one object keyed by dataset name, for example ``{"work_items": [...]}``.
"""

from __future__ import annotations

from enum import StrEnum

from delivery_contracts.base import ContractModel
from delivery_contracts.context import (
    Assumption,
    Dependency,
    MasterDataTable,
    Milestone,
    Sku,
    UatScenario,
)
from delivery_contracts.finance import (
    ApprovedChangeRequest,
    ContingencyDrawdown,
    ContingencyReserve,
    Contract,
    MilestonePayment,
    PlannedValueEntry,
    RateCardEntry,
    WorkstreamBudget,
)
from delivery_contracts.program import Person, Program, StaffingRecord, Workstream
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem


class SourceOperation(StrEnum):
    """A read operation of the source interface."""

    LIST_PROGRAMS = "list_programs"
    GET_PROGRAM = "get_program"
    GET_WORK_ITEMS = "get_work_items"
    GET_STAFFING = "get_staffing"
    GET_FINANCE = "get_finance"
    GET_CONTEXT = "get_context"
    GET_TRANSCRIPTS = "get_transcripts"


PROGRAMS_DATASET = "programs"
"""Key of the ``list_programs`` reply: a list of Program records."""

OPERATION_DATASETS: dict[SourceOperation, tuple[str, ...]] = {
    SourceOperation.GET_PROGRAM: ("program", "workstreams", "people"),
    SourceOperation.GET_WORK_ITEMS: ("work_items",),
    SourceOperation.GET_STAFFING: ("staffing",),
    SourceOperation.GET_FINANCE: (
        "contract",
        "rate_card",
        "workstream_budgets",
        "planned_value",
        "contingency_reserve",
        "contingency_drawdowns",
        "milestone_payments",
        "change_requests",
    ),
    SourceOperation.GET_CONTEXT: (
        "milestones",
        "master_data_tables",
        "skus",
        "uat_scenarios",
        "assumptions",
        "dependencies",
    ),
    SourceOperation.GET_TRANSCRIPTS: ("transcripts",),
}
"""Datasets returned by each week operation; together they hold every weekly snapshot file."""

WEEK_OPERATIONS: tuple[SourceOperation, ...] = tuple(OPERATION_DATASETS)
"""Operations keyed by Program ID and week, in interface order."""

DATASET_MODELS: dict[str, type[ContractModel]] = {
    "program": Program,
    "workstreams": Workstream,
    "people": Person,
    "work_items": WorkItem,
    "staffing": StaffingRecord,
    "milestones": Milestone,
    "contract": Contract,
    "rate_card": RateCardEntry,
    "workstream_budgets": WorkstreamBudget,
    "planned_value": PlannedValueEntry,
    "contingency_reserve": ContingencyReserve,
    "contingency_drawdowns": ContingencyDrawdown,
    "milestone_payments": MilestonePayment,
    "change_requests": ApprovedChangeRequest,
    "master_data_tables": MasterDataTable,
    "skus": Sku,
    "uat_scenarios": UatScenario,
    "assumptions": Assumption,
    "dependencies": Dependency,
    "transcripts": Transcript,
}
"""Contract model of each dataset's records."""

OBJECT_DATASETS = frozenset({"program", "contract", "contingency_reserve"})
"""Datasets that hold one object; every other dataset is a list of records."""

PLAN_DATASETS = frozenset({"planned_value"})
"""Datasets holding a forward plan, whose ``week`` fields may lie after the requested week.

Every other dataset holds only what was known by the end of the requested week.
"""
