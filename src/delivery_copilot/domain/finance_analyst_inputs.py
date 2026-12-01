"""Select and render the Finance Analyst's inputs: relevant records only (NFR-7, FR-13-15).

Code, not the model, decides what the analyst reads: the finance, EVM and contingency facts
(ID, value text, unit), this week's code Signals, the contingency drawdowns (each amount as its
fact ID) and the week's timesheets of people who logged hours on an open Work Item outside
the Workstreams they are staffed on this week (none, when they have no staffing record that
week). A timesheet shows the role, the staffed
Workstreams and all that person's entries of the week; never a person ID or name. The whole
is one JSON document.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final

from delivery_contracts.base import ContractModel
from delivery_contracts.facts import FactRegistry
from delivery_contracts.finance import ContingencyDrawdown
from delivery_contracts.program import Person, StaffingRecord
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.compute_contingency import drawdown_fact_id
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.runs import WeekSnapshot

FINANCE_FACT_NAMESPACES: Final = frozenset(
    {
        # Story 2.4: finance, margin, burn and Milestone terms.
        "contract_value",
        "approved_change_requests",
        "budget",
        "planned_value",
        "earned_value",
        "actual_cost",
        "burn_vs_plan",
        "eac",
        "planned_margin",
        "forecast_margin",
        "margin_vs_plan",
        "contingency_reserve",
        "contingency_used",
        "contingency_remaining",
        "penalty_exposure",
        "bonus_at_risk",
        # Story 2.5: EVM and Earned Schedule.
        "cost_variance",
        "schedule_variance",
        "cpi",
        "spi",
        "etc",
        "earned_schedule",
        "schedule_variance_time",
        "spi_time",
        # Story 2.6: contingency drawdowns.
        "contingency_drawdown",
        "contingency_linked",
        "contingency_unlinked",
    }
)
"""Facts the Finance Analyst explains: finance, EVM and contingency figures."""

INPUT_DATASETS: Final = ("work_items", "staffing", "people", "contingency_drawdowns")
"""Source datasets the Finance Analyst's records are selected from."""

UNSTAFFED_ROLE: Final = "Unstaffed"
"""The role shown for a person with no staffing record this week and no known role."""

type Json = dict[str, object]
"""One JSON object of the document."""


def _records[M: ContractModel](snapshot: WeekSnapshot, name: str, model: type[M]) -> list[M]:
    result = snapshot.datasets.get(name)
    if result is None:
        return []
    return [record for record in result.valid if isinstance(record, model)]


def _facts(registry: FactRegistry) -> list[Json]:
    facts: list[Json] = []
    for fact in registry:
        if fact.fact_id.split(".", 1)[0] not in FINANCE_FACT_NAMESPACES:
            continue
        shown = resolve_fact(registry, fact.fact_id)
        facts.append({"fact_id": fact.fact_id, "value": shown.text, "unit": fact.unit.value})
    return facts


def _signal(signal: Signal) -> Json:
    return {
        "signal_id": signal.signal_id,
        "category": int(signal.category),
        "level": signal.level.value,
        "anchors": signal.anchors.model_dump(mode="json", exclude_defaults=True),
        "description": signal.description,
    }


def _drawdown(drawdown: ContingencyDrawdown, registry: FactRegistry) -> Json:
    amount = drawdown_fact_id(drawdown.drawdown_id)
    return {
        "drawdown_id": drawdown.drawdown_id,
        "week": drawdown.week,
        "amount_fact_id": amount if amount in registry else None,
        "reason": drawdown.reason,
        "work_item_id": drawdown.work_item_id,
        "risk_id": drawdown.risk_id,
        "dependency_id": drawdown.dependency_id,
    }


@dataclass
class _Person:
    roles: set[str] = field(default_factory=set)
    workstream_ids: set[str] = field(default_factory=set)
    entries: list[Json] = field(default_factory=list)
    outside: bool = False


def _is_open(item: WorkItem) -> bool:
    return item.status_history[-1].status is not WorkItemStatus.DONE


def _timesheets(
    staffing: Iterable[StaffingRecord],
    items: Iterable[WorkItem],
    roles: Mapping[str, str],
    week: int,
) -> list[Json]:
    """This week's timesheets of people with hours on an open Work Item outside their staffing.

    A person with no staffing record this week is staffed on no Workstream; their role comes
    from ``roles`` (the ``people`` dataset), or is ``Unstaffed`` when unknown.
    """
    people: dict[str, _Person] = {}
    for record in staffing:
        if record.week == week:
            staffed = people.setdefault(record.person_id, _Person())
            staffed.roles.add(record.role)
            staffed.workstream_ids.add(record.workstream_id)
    for item in sorted(items, key=lambda item: item.work_item_id):
        for entry in item.logged_hours:
            if entry.week != week:
                continue
            person = people.get(entry.person_id)
            if person is None:
                role = roles.get(entry.person_id, UNSTAFFED_ROLE)
                person = people[entry.person_id] = _Person(roles={role})
            person.entries.append(
                {
                    "work_item_id": item.work_item_id,
                    "workstream_id": item.workstream_id,
                    "status": item.status_history[-1].status.value,
                    "hours": str(entry.hours),
                }
            )
            if _is_open(item) and item.workstream_id not in person.workstream_ids:
                person.outside = True
    flagged = sorted(
        (person for person in people.values() if person.outside),
        key=lambda person: (
            [str(entry["work_item_id"]) for entry in person.entries],
            sorted(person.roles),
        ),
    )
    return [
        {
            "role": " / ".join(sorted(person.roles)),
            "staffed_workstream_ids": sorted(person.workstream_ids),
            "entries": person.entries,
        }
        for person in flagged
    ]


def select_finance_analyst_inputs(
    snapshot: WeekSnapshot, config: ProgramConfig, computed: ComputeResult
) -> Json:
    """Return the records the Finance Analyst reads this week, as one JSON-ready object."""
    registry = computed.registry
    return {
        "program_id": config.program_id,
        "week": snapshot.week,
        "workstreams": [ws.model_dump(mode="json") for ws in config.workstreams],
        "facts": _facts(registry),
        "code_signals": [_signal(signal) for signal in computed.signals],
        "contingency_drawdowns": [
            _drawdown(d, registry)
            for d in _records(snapshot, "contingency_drawdowns", ContingencyDrawdown)
        ],
        "timesheets": _timesheets(
            _records(snapshot, "staffing", StaffingRecord),
            _records(snapshot, "work_items", WorkItem),
            {p.person_id: p.role for p in _records(snapshot, "people", Person)},
            snapshot.week,
        ),
        "missing_datasets": [name for name in INPUT_DATASETS if name not in snapshot.datasets],
    }


def render_finance_analyst_inputs(inputs: Json) -> str:
    """Return the inputs as the user prompt: one indented JSON document, keys in order."""
    return json.dumps(inputs, indent=2, ensure_ascii=False)
