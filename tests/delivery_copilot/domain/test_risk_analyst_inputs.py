"""Code selects the Risk Analyst's inputs: relevant records only, never the week (NFR-7)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.boundary import validate_records
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES
from delivery_contracts.program_config import (
    AnalystInputLimits,
    ProgramConfig,
    SourceConfig,
    WorkstreamConfig,
)
from delivery_contracts.signals import Signal, WorkItemCitation
from delivery_contracts.source import DATASET_MODELS
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.risk_analyst_inputs import (
    render_risk_analyst_inputs,
    select_risk_analyst_inputs,
)
from delivery_copilot.domain.runs import WeekSnapshot

WEEK = 5

WorkItemFactory = Callable[..., WorkItem]
"""The ``work_item`` fixture: builds a valid Work Item; keywords replace raw fields."""


def at_ten(day: date) -> str:
    return datetime(day.year, day.month, day.day, 10, tzinfo=UTC).isoformat()


def _config(**limits: int) -> ProgramConfig:
    return ProgramConfig(
        program_id="PRG-HC",
        workstreams=(WorkstreamConfig(workstream_id="WS-A", name="Alpha"),),
        sources=(SourceConfig(module="mcp_delivery_data.server"),),
        model_roles=DEFAULT_MODEL_ROLES,
        analyst_inputs=AnalystInputLimits(**limits),
    )


def _status(status: str, day: int) -> dict[str, str]:
    return {"status": status, "changed_at": at_ten(date(2026, 3, day))}


def _transcript(transcript_id: str, week: int, texts: list[str]) -> dict[str, Any]:
    return {
        "transcript_id": transcript_id,
        "week": week,
        "held_at": datetime(2026, 3, 2, 10, tzinfo=UTC).isoformat(),
        "participants": [{"speaker_id": "SPK-01", "role": "Architect"}],
        "utterances": [
            {"utterance_id": f"{transcript_id}-U{index:02d}", "speaker_id": "SPK-01", "text": text}
            for index, text in enumerate(texts, start=1)
        ],
    }


def _datasets(work_item: WorkItemFactory) -> dict[str, list[Any]]:
    items = [
        work_item("A-1", dependency_ids=["DEP-01"]),  # needs the Blocked Dependency
        work_item("A-2", status_history=[_status("To Do", 2), _status("Blocked", 9)]),
        work_item("A-3", on_critical_path=True),
        work_item("A-4", current_due="2026-03-27"),  # slipped a week
        work_item("A-5", description="Reopened after the client asked for more"),
        work_item("A-9"),  # nothing points to it: not relevant
    ]
    return {
        "work_items": [item.model_dump(mode="json") for item in items],
        "dependencies": [
            {
                "dependency_id": "DEP-01",
                "description": "Client delivers the data extract",
                "owner_role": "Migration Lead",
                "provider_type": "Client",
                "needed_by": "2026-04-17",
                "status": "Blocked",
                "work_item_ids": ["A-1"],
                "milestone_id": "MS-01",
            },
            {
                "dependency_id": "DEP-02",
                "description": "Bank sends test files",
                "owner_role": "Developer",
                "provider_type": "Third party",
                "needed_by": "2026-04-03",
                "status": "Resolved",
                "work_item_ids": ["A-9"],
            },
        ],
        "assumptions": [
            {
                "assumption_id": "ASM-01",
                "description": "Tables are ready before testing",
                "owner_role": "Migration Lead",
                "status_by_week": [{"week": 4, "status": "Open"}, {"week": 5, "status": "Open"}],
            },
            {
                "assumption_id": "ASM-02",
                "description": "Users are released for testing",
                "owner_role": "Test Lead",
                "status_by_week": [{"week": 5, "status": "Validated"}],
            },
        ],
        "milestones": [
            {
                "milestone_id": "MS-01",
                "name": "Rehearsal",
                "baseline_date": "2026-05-08",
                "forecast_date": "2026-05-18",
            },
            {
                "milestone_id": "MS-02",
                "name": "Go-live",
                "baseline_date": "2026-06-08",
                "forecast_date": "2026-06-08",
            },
        ],
        "transcripts": [
            _transcript("TR-04-1", 4, ["Last week we were fine"]),
            _transcript("TR-05-1", 5, ["The extract is late", "We may miss the rehearsal"]),
        ],
        "skus": [
            {
                "sku_id": "SKU-1",
                "table_id": "T-1",
                "description": "Bolt",
                "cleansing_status": "Cleansed",
            }
        ],
    }


def _snapshot(datasets: dict[str, list[Any]]) -> WeekSnapshot:
    results = {
        name: validate_records(DATASET_MODELS[name], records, source=name)
        for name, records in datasets.items()
    }
    loaded: dict[str, Any] = results
    return WeekSnapshot(program_id="PRG-HC", week=WEEK, datasets=loaded, gaps=())


def _computed() -> ComputeResult:
    registry = FactRegistry()
    for fact_id, value in (("contract_value.program", "1000000"), ("cpi.program", "0.9")):
        registry.add(
            Fact.model_validate(
                {
                    "fact_id": fact_id,
                    "value": Decimal(value),
                    "unit": FactUnit.MONEY if fact_id.startswith("contract") else FactUnit.RATIO,
                    "currency": "EUR" if fact_id.startswith("contract") else None,
                    "sources": (SourceReference(dataset="contract"),),
                }
            )
        )
    signal = Signal(
        signal_id="SIG-005-001",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(dependency_ids=("DEP-01",)),
        citations=(WorkItemCitation(work_item_id="A-1"),),
        week=WEEK,
        level=RiskLevel.HIGH,
        description="DEP-01 is Blocked on the critical path",
    )
    return ComputeResult(registry=registry, signals=(signal,))


# Any: the rendered inputs are a JSON document.
def _selected(work_item: WorkItemFactory, **limits: int) -> dict[str, Any]:
    document = render_risk_analyst_inputs(
        select_risk_analyst_inputs(_snapshot(_datasets(work_item)), _config(**limits), _computed())
    )
    parsed: dict[str, Any] = json.loads(document)
    return parsed


def test_only_relevant_work_items_are_selected_most_relevant_first(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(work_item)

    assert [item["work_item_id"] for item in selected["work_items"]] == [
        "A-1",
        "A-2",
        "A-3",
        "A-4",
        "A-5",
    ]
    first = selected["work_items"][0]
    assert first["status"] == "To Do"
    assert "owner_id" not in first  # people are never sent, only roles
    assert "logged_hours" not in first
    assert selected["omitted"]["work_items"] == 0


def test_the_work_item_limit_keeps_the_most_relevant_and_counts_the_rest(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(work_item, max_work_items=2)

    assert [item["work_item_id"] for item in selected["work_items"]] == ["A-1", "A-2"]
    assert selected["omitted"]["work_items"] == 3


def test_only_this_weeks_utterances_are_selected_up_to_the_limit(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(work_item, max_utterances=1)

    assert selected["utterances"] == [
        {
            "transcript_id": "TR-05-1",
            "utterance_id": "TR-05-1-U01",
            "speaker_id": "SPK-01",
            "speaker_role": "Architect",
            "text": "The extract is late",
        }
    ]
    assert selected["omitted"]["utterances"] == 1


def test_open_dependencies_and_unvalidated_assumptions_are_selected(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(work_item)

    assert [d["dependency_id"] for d in selected["dependencies"]] == ["DEP-01"]
    assert [a["assumption_id"] for a in selected["assumptions"]] == ["ASM-01"]
    assert selected["assumptions"][0]["status_by_week"][-1] == {"week": 5, "status": "Open"}


def test_milestones_carry_the_impact_code_computes_from_the_data(
    work_item: WorkItemFactory,
) -> None:
    milestones = {m["milestone_id"]: m for m in _selected(work_item)["milestones"]}

    # 10 days late reaches the 10-day minimum for impact 4.
    assert milestones["MS-01"]["code_impact"] == {
        "impact": 4,
        "anchor": "critical-path delay against a Milestone",
    }
    assert milestones["MS-02"]["code_impact"] is None


def test_thresholds_facts_signals_and_workstreams_are_included(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(work_item)

    assert selected["program_id"] == "PRG-HC"
    assert selected["week"] == WEEK
    assert selected["impact_thresholds"]["schedule_delay_days"] == ["1", "5", "10", "20"]
    assert selected["workstreams"] == [{"workstream_id": "WS-A", "name": "Alpha"}]
    # Only the facts a Risk needs: the contract value, not the CPI.
    assert [fact["fact_id"] for fact in selected["facts"]] == ["contract_value.program"]
    assert selected["code_signals"][0]["signal_id"] == "SIG-005-001"
    assert selected["code_signals"][0]["anchors"] == {"dependency_ids": ["DEP-01"]}


def test_the_rest_of_the_week_is_never_sent(work_item: WorkItemFactory) -> None:
    document = render_risk_analyst_inputs(
        select_risk_analyst_inputs(_snapshot(_datasets(work_item)), _config(), _computed())
    )

    for absent in ("A-9", "DEP-02", "ASM-02", "TR-04-1", "SKU-1", "Last week we were fine"):
        assert absent not in document


def test_a_dataset_that_did_not_load_is_named_not_fatal(work_item: WorkItemFactory) -> None:
    datasets = _datasets(work_item)
    del datasets["transcripts"]
    selected = json.loads(
        render_risk_analyst_inputs(
            select_risk_analyst_inputs(_snapshot(datasets), _config(), _computed())
        )
    )

    assert selected["utterances"] == []
    assert selected["missing_datasets"] == ["transcripts"]


def test_rendering_is_deterministic(work_item: WorkItemFactory) -> None:
    snapshot = _snapshot(_datasets(work_item))
    first = render_risk_analyst_inputs(select_risk_analyst_inputs(snapshot, _config(), _computed()))
    second = render_risk_analyst_inputs(
        select_risk_analyst_inputs(snapshot, _config(), _computed())
    )
    assert first == second


def test_a_work_item_named_only_by_a_blocked_dependency_is_selected_first_with_its_id(
    work_item: WorkItemFactory,
) -> None:
    datasets = _datasets(work_item)
    datasets["work_items"].append(work_item("A-0").model_dump(mode="json"))  # no dependency_ids
    datasets["dependencies"][0]["work_item_ids"] = ["A-0", "A-1"]
    selected = json.loads(
        render_risk_analyst_inputs(
            select_risk_analyst_inputs(_snapshot(datasets), _config(), _computed())
        )
    )

    first = selected["work_items"][0]
    assert first["work_item_id"] == "A-0"
    assert first["dependency_ids"] == ["DEP-01"]


def test_a_late_utterance_naming_a_selected_record_survives_the_cut(
    work_item: WorkItemFactory,
) -> None:
    datasets = _datasets(work_item)
    datasets["transcripts"][1] = _transcript(
        "TR-05-1",
        5,
        ["Good morning", "Nothing new", "Weather talk", "A-3 slipped again", "MS-01 at risk"],
    )
    selected = json.loads(
        render_risk_analyst_inputs(
            select_risk_analyst_inputs(_snapshot(datasets), _config(max_utterances=3), _computed())
        )
    )

    # Utterances naming a selected record come first, in time order, then the rest.
    assert [u["text"] for u in selected["utterances"]] == [
        "A-3 slipped again",
        "MS-01 at risk",
        "Good morning",
    ]
    assert selected["omitted"]["utterances"] == 2


def test_an_id_inside_a_longer_id_does_not_count_as_a_mention(
    work_item: WorkItemFactory,
) -> None:
    datasets = _datasets(work_item)
    datasets["transcripts"][1] = _transcript("TR-05-1", 5, ["First", "A-30 is fine"])
    selected = json.loads(
        render_risk_analyst_inputs(
            select_risk_analyst_inputs(_snapshot(datasets), _config(max_utterances=1), _computed())
        )
    )

    assert [u["text"] for u in selected["utterances"]] == ["First"]
