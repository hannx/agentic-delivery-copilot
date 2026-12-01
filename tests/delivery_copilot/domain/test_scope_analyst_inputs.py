"""Code selects the Scope Analyst's inputs: relevant records only, never the week (NFR-7)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

from delivery_contracts.boundary import validate_records
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES
from delivery_contracts.program_config import (
    AnalystInputLimits,
    ProgramConfig,
    SourceConfig,
    WorkstreamConfig,
)
from delivery_contracts.source import DATASET_MODELS
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.scope_analyst_inputs import (
    render_scope_analyst_inputs,
    select_scope_analyst_inputs,
)
from delivery_copilot.domain.untrusted_text import mark_untrusted

WEEK = 6
START = date(2026, 2, 2)  # week 6 starts on 2026-03-09

WorkItemFactory = Callable[..., WorkItem]


def _at_ten(day: date) -> str:
    return datetime(day.year, day.month, day.day, 10, tzinfo=UTC).isoformat()


def _config(**limits: int) -> ProgramConfig:
    return ProgramConfig(
        program_id="PRG-HC",
        workstreams=(WorkstreamConfig(workstream_id="WS-A", name="Alpha"),),
        sources=(SourceConfig(module="mcp_delivery_data.server"),),
        model_roles=DEFAULT_MODEL_ROLES,
        analyst_inputs=AnalystInputLimits(**limits),
    )


def _transcript(transcript_id: str, week: int, texts: list[str]) -> dict[str, Any]:
    return {
        "transcript_id": transcript_id,
        "week": week,
        "held_at": _at_ten(date(2026, 3, 10)),
        "participants": [{"speaker_id": "SPK-01", "role": "Workstream Lead"}],
        "utterances": [
            {
                "utterance_id": f"{transcript_id}-U{index:02d}",
                "speaker_id": "SPK-01",
                "text": mark_untrusted(text),
            }
            for index, text in enumerate(texts, start=1)
        ],
    }


def _reopened(work_item: WorkItemFactory) -> WorkItem:
    return work_item(
        "R-1",
        title=mark_untrusted("Deliver the report pack"),
        acceptance_criteria=[mark_untrusted("Five reports")],
        requirement_links=["REQ-1"],
        description=mark_untrusted("Client asked for more reports"),
        status_history=[
            {"status": "To Do", "changed_at": _at_ten(date(2026, 2, 2))},
            {"status": "Done", "changed_at": _at_ten(date(2026, 2, 27))},
            {"status": "Reopened", "changed_at": _at_ten(date(2026, 3, 10))},
        ],
        logged_hours=[{"week": 6, "person_id": "P-001", "hours": "12"}],
    )


def _datasets(work_item: WorkItemFactory) -> dict[str, list[Any]]:
    items = [
        _reopened(work_item),
        work_item("A-1", title=mark_untrusted("Build the interface")),
        work_item("A-2", title=mark_untrusted("Configure the tax engine")),
        work_item("A-3", title=mark_untrusted("Load the test data")),
        work_item("A-9", title=mark_untrusted("Never mentioned")),
    ]
    return {
        "program": [
            {
                "program_id": "PRG-HC",
                "name": "Health check",
                "start_date": "2026-02-02",
                "weeks": 20,
            }
        ],
        "work_items": [item.model_dump(mode="json") for item in items],
        "change_requests": [
            {
                "change_request_id": "CR-01",
                "title": "Extra interface",
                "approved_on": "2026-03-01",
                "value": "1000",
                "added_hours": "10",
            }
        ],
        "transcripts": [
            _transcript("TR-05-1", 5, ["Last week A-9 was fine"]),
            _transcript(
                "TR-06-1",
                6,
                [
                    "Good morning",
                    "A-2 needs one more screen, it's just a quick fix",
                    "R-1 was reopened for three more reports",
                    "We are on A-1, and A-2 again",
                    "Also configure the tax engine for the second country",
                    "We will load the test data on Friday",
                ],
            ),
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


# Any: the rendered inputs are a JSON document.
def _selected(datasets: dict[str, list[Any]], **limits: int) -> dict[str, Any]:
    document = render_scope_analyst_inputs(
        select_scope_analyst_inputs(_snapshot(datasets), _config(**limits))
    )
    parsed: dict[str, Any] = json.loads(document)
    return parsed


def test_reopened_work_items_come_from_code_with_criteria_and_no_hours(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_datasets(work_item))

    assert selected["reopened_work_items"] == [
        {
            "work_item_id": "R-1",
            "workstream_id": "WS-A",
            "title": mark_untrusted("Deliver the report pack"),
            "delivered_week": 4,
            "reopen_weeks": [6],
            "current_status": "Reopened",
            "acceptance_criteria": [mark_untrusted("Five reports")],
            "requirement_links": ["REQ-1"],
            "description": mark_untrusted("Client asked for more reports"),
        }
    ]
    assert "hours" not in json.dumps(selected["reopened_work_items"])


def test_work_items_named_in_this_weeks_utterances_are_ranked_by_mentions(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_datasets(work_item))

    # A-2: named twice by ID and once by title; A-1 and A-3 once (A-3 by title only).
    assert [item["work_item_id"] for item in selected["work_items"]] == ["A-2", "A-1", "A-3"]
    first = selected["work_items"][0]
    assert first["title"] == mark_untrusted("Configure the tax engine")
    assert first["acceptance_criteria"] == ["Criterion of A-2"]  # as loaded, unchanged
    assert "owner_id" not in first
    assert "logged_hours" not in first
    assert "estimate_hours" not in first
    assert selected["omitted"]["work_items"] == 0


def test_a_reopened_work_item_is_not_repeated_among_the_named_work_items(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_datasets(work_item))
    assert "R-1" not in {item["work_item_id"] for item in selected["work_items"]}


def test_the_work_item_limit_keeps_the_most_named_and_counts_the_rest(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_datasets(work_item), max_work_items=1)

    assert [item["work_item_id"] for item in selected["work_items"]] == ["A-2"]
    assert selected["omitted"]["work_items"] == 2


def test_utterances_naming_a_selected_record_come_first_up_to_the_limit(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_datasets(work_item), max_utterances=5)

    assert [u["utterance_id"] for u in selected["utterances"]] == [
        "TR-06-1-U02",
        "TR-06-1-U03",
        "TR-06-1-U04",
        "TR-06-1-U05",
        "TR-06-1-U06",
    ]
    assert selected["utterances"][0] == {
        "transcript_id": "TR-06-1",
        "utterance_id": "TR-06-1-U02",
        "speaker_id": "SPK-01",
        "speaker_role": "Workstream Lead",
        "text": mark_untrusted("A-2 needs one more screen, it's just a quick fix"),
    }
    assert selected["omitted"]["utterances"] == 1


def test_approved_change_requests_are_sent_by_id_and_marked_title_only(
    work_item: WorkItemFactory,
) -> None:
    selected = _selected(_datasets(work_item))

    assert selected["approved_change_requests"] == [
        {"change_request_id": "CR-01", "title": mark_untrusted("Extra interface")}
    ]


def test_the_rest_of_the_week_is_never_sent(work_item: WorkItemFactory) -> None:
    document = render_scope_analyst_inputs(
        select_scope_analyst_inputs(_snapshot(_datasets(work_item)), _config())
    )

    for absent in ("A-9", "TR-05-1", "SKU-1", "Never mentioned", "added_hours", "1000"):
        assert absent not in document
    assert json.loads(document)["week"] == WEEK
    assert json.loads(document)["program_id"] == "PRG-HC"


def test_missing_datasets_are_named_not_fatal(work_item: WorkItemFactory) -> None:
    datasets = _datasets(work_item)
    del datasets["transcripts"]
    del datasets["program"]
    selected = _selected(datasets)

    assert selected["utterances"] == []
    assert selected["reopened_work_items"] == []
    assert selected["work_items"] == []
    assert selected["missing_datasets"] == ["program", "transcripts"]


def test_rendering_is_deterministic(work_item: WorkItemFactory) -> None:
    snapshot = _snapshot(_datasets(work_item))
    first = render_scope_analyst_inputs(select_scope_analyst_inputs(snapshot, _config()))
    assert first == render_scope_analyst_inputs(select_scope_analyst_inputs(snapshot, _config()))


def test_a_title_inside_a_longer_word_does_not_name_the_work_item(
    work_item: WorkItemFactory,
) -> None:
    datasets = _datasets(work_item)
    datasets["work_items"].append(
        work_item("T-1", title=mark_untrusted("Test")).model_dump(mode="json")
    )
    datasets["transcripts"][1] = _transcript("TR-06-1", 6, ["Retesting starts; testing is late"])
    assert "T-1" not in {item["work_item_id"] for item in _selected(datasets)["work_items"]}

    datasets["transcripts"][1] = _transcript("TR-06-1", 6, ["The test is late"])
    assert "T-1" in {item["work_item_id"] for item in _selected(datasets)["work_items"]}
