"""Code selects the Finance Analyst's inputs: facts, Signals, drawdowns, timesheets (NFR-7)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.boundary import validate_records
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES
from delivery_contracts.program_config import ProgramConfig, SourceConfig, WorkstreamConfig
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_contracts.source import DATASET_MODELS
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.finance_analyst_inputs import (
    render_finance_analyst_inputs,
    select_finance_analyst_inputs,
)
from delivery_copilot.domain.runs import WeekSnapshot

WEEK = 5

WorkItemFactory = Callable[..., WorkItem]


def _config() -> ProgramConfig:
    return ProgramConfig(
        program_id="PRG-HC",
        workstreams=(
            WorkstreamConfig(workstream_id="WS-A", name="Alpha"),
            WorkstreamConfig(workstream_id="WS-B", name="Beta"),
        ),
        sources=(SourceConfig(module="mcp_delivery_data.server"),),
        model_roles=DEFAULT_MODEL_ROLES,
    )


def _hours(week: int, person: str, hours: str) -> dict[str, Any]:
    return {"week": week, "person_id": person, "hours": hours}


def _done() -> list[dict[str, str]]:
    return [
        {"status": "To Do", "changed_at": datetime(2026, 3, 2, 10, tzinfo=UTC).isoformat()},
        {"status": "Done", "changed_at": datetime(2026, 3, 30, 10, tzinfo=UTC).isoformat()},
    ]


def _staffing(person: str, workstream: str, role: str, week: int = WEEK) -> dict[str, Any]:
    return {
        "week": week,
        "workstream_id": workstream,
        "person_id": person,
        "role": role,
        "allocation": "1",
        "absence_days": "0",
    }


def _datasets(work_item: WorkItemFactory) -> dict[str, list[Any]]:
    items = [
        # P-001 is staffed on WS-A but books this week on open B-1: selected.
        work_item("B-1", workstream_id="WS-B", logged_hours=[_hours(WEEK, "P-001", "40")]),
        work_item("A-1", logged_hours=[_hours(WEEK, "P-001", "2"), _hours(WEEK - 1, "P-001", "8")]),
        # P-002 books on a Done Work Item of WS-B: hours after close, not this defect.
        work_item(
            "B-2",
            workstream_id="WS-B",
            status_history=_done(),
            logged_hours=[_hours(WEEK, "P-002", "4")],
        ),
        # P-003 is staffed on both Workstreams: no defect.
        work_item("B-3", workstream_id="WS-B", logged_hours=[_hours(WEEK, "P-003", "6")]),
        # P-004 booked outside only in an earlier week: not this week's defect.
        work_item("B-4", workstream_id="WS-B", logged_hours=[_hours(WEEK - 1, "P-004", "5")]),
        # P-005 and P-006 have no staffing this week: staffed on no Workstream.
        work_item("B-5", workstream_id="WS-B", logged_hours=[_hours(WEEK, "P-005", "3")]),
        work_item("B-6", workstream_id="WS-B", logged_hours=[_hours(WEEK, "P-006", "1")]),
    ]
    return {
        "work_items": [item.model_dump(mode="json") for item in items],
        "staffing": [
            _staffing("P-001", "WS-A", "Developer"),
            _staffing("P-001", "WS-A", "Developer", week=WEEK - 1),
            _staffing("P-002", "WS-A", "Tester"),
            _staffing("P-003", "WS-A", "Architect"),
            _staffing("P-003", "WS-B", "Architect"),
            _staffing("P-004", "WS-A", "Analyst"),
            _staffing("P-005", "WS-A", "Analyst", week=WEEK - 1),
        ],
        "people": [{"person_id": "P-005", "display_name": "Sample Member", "role": "Analyst"}],
        "contingency_drawdowns": [
            {"drawdown_id": "CD-1", "week": 3, "amount": "1000", "reason": "Extra tester"},
            {
                "drawdown_id": "CD-2",
                "week": 4,
                "amount": "500",
                "reason": "Rework",
                "work_item_id": "A-1",
            },
        ],
    }


def _snapshot(datasets: dict[str, list[Any]]) -> WeekSnapshot:
    results = {
        name: validate_records(DATASET_MODELS[name], records, source=name)
        for name, records in datasets.items()
    }
    loaded: dict[str, Any] = results
    return WeekSnapshot(program_id="PRG-HC", week=WEEK, datasets=loaded, gaps=())


def _fact(identifier: str, value: str, unit: FactUnit) -> Fact:
    return Fact.model_validate(
        {
            "fact_id": identifier,
            "value": Decimal(value),
            "unit": unit,
            "currency": "EUR" if unit is FactUnit.MONEY else None,
            "sources": (SourceReference(dataset="contract"),),
        }
    )


def _computed() -> ComputeResult:
    registry = FactRegistry()
    for fact in (
        _fact("margin_vs_plan.program", "-0.02", FactUnit.PERCENT),
        _fact("cpi.workstream.ws_a", "0.9", FactUnit.RATIO),
        _fact("contingency_drawdown.drawdown.cd_1", "1000", FactUnit.MONEY),
        _fact("sku_count.program", "3", FactUnit.COUNT),  # not a finance fact
    ):
        registry.add(fact)
    signal = Signal(
        signal_id="SIG-005-001",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(drawdown_ids=("CD-1",)),
        citations=(WorkItemCitation(work_item_id="A-1"),),
        week=WEEK,
        level=RiskLevel.LOW,
        description="Drawdown CD-1 is not linked",
    )
    return ComputeResult(registry=registry, signals=(signal,))


# Any: the rendered inputs are a JSON document.
def _selected(snapshot: WeekSnapshot) -> dict[str, Any]:
    parsed: dict[str, Any] = json.loads(
        render_finance_analyst_inputs(
            select_finance_analyst_inputs(snapshot, _config(), _computed())
        )
    )
    return parsed


def test_only_finance_evm_and_contingency_facts_with_their_value_text(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_snapshot(_datasets(work_item)))
    assert (selected["program_id"], selected["week"]) == ("PRG-HC", WEEK)
    assert selected["facts"] == [
        {"fact_id": "margin_vs_plan.program", "value": "-2.0%", "unit": "percent"},
        {"fact_id": "cpi.workstream.ws_a", "value": "0.9000", "unit": "ratio"},
        {
            "fact_id": "contingency_drawdown.drawdown.cd_1",
            "value": "EUR 1,000.00",
            "unit": "money",
        },
    ]
    [signal] = selected["code_signals"]
    assert signal["signal_id"] == "SIG-005-001"
    assert signal["category"] == 7


def test_drawdowns_carry_their_amount_as_a_fact_id_never_the_amount(
    work_item: WorkItemFactory,
) -> None:
    drawdowns = _selected(_snapshot(_datasets(work_item)))["contingency_drawdowns"]
    assert drawdowns[0] == {
        "drawdown_id": "CD-1",
        "week": 3,
        "amount_fact_id": "contingency_drawdown.drawdown.cd_1",
        "reason": "Extra tester",
        "work_item_id": None,
        "risk_id": None,
        "dependency_id": None,
    }
    assert drawdowns[1]["amount_fact_id"] is None  # not registered this run
    assert "amount" not in drawdowns[0]


def test_only_timesheets_with_hours_on_an_open_work_item_outside_the_staffing(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_snapshot(_datasets(work_item)))
    assert selected["timesheets"] == [
        {
            "role": "Developer",
            "staffed_workstream_ids": ["WS-A"],
            "entries": [
                {"work_item_id": "A-1", "workstream_id": "WS-A", "status": "To Do", "hours": "2"},
                {"work_item_id": "B-1", "workstream_id": "WS-B", "status": "To Do", "hours": "40"},
            ],
        },
        {
            "role": "Analyst",  # from the people dataset
            "staffed_workstream_ids": [],
            "entries": [
                {"work_item_id": "B-5", "workstream_id": "WS-B", "status": "To Do", "hours": "3"},
            ],
        },
        {
            "role": "Unstaffed",  # no staffing and no known role
            "staffed_workstream_ids": [],
            "entries": [
                {"work_item_id": "B-6", "workstream_id": "WS-B", "status": "To Do", "hours": "1"},
            ],
        },
    ]
    assert selected["missing_datasets"] == []


def test_no_person_id_reaches_the_document(work_item: WorkItemFactory) -> None:
    document = render_finance_analyst_inputs(
        select_finance_analyst_inputs(_snapshot(_datasets(work_item)), _config(), _computed())
    )
    assert "P-00" not in document
    assert "person" not in document
    assert "Sample Member" not in document


def test_missing_datasets_are_named_and_give_no_records() -> None:
    selected = _selected(WeekSnapshot(program_id="PRG-HC", week=WEEK, datasets={}, gaps=()))
    assert selected["timesheets"] == []
    assert selected["contingency_drawdowns"] == []
    assert selected["missing_datasets"] == [
        "work_items",
        "staffing",
        "people",
        "contingency_drawdowns",
    ]
