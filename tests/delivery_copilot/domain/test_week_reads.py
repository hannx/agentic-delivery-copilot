"""Week reads for the Follow-up subagents: capped, marked, with left-out counts (Story 6.2)."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

import pytest

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program_config import AnalystInputLimits
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.queries import QueryError
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import mark_untrusted
from delivery_copilot.domain.week_reads import WeekReader

WorkItemFactory = Callable[..., WorkItem]


def _transcript(transcript_id: str, week: int, held_at: str, *said: tuple[str, str]) -> Transcript:
    return Transcript.model_validate(
        {
            "transcript_id": transcript_id,
            "week": week,
            "held_at": held_at,
            "participants": [
                {"speaker_id": "P-001", "role": "Test lead"},
                {"speaker_id": "P-002", "role": "Client lead"},
            ],
            "utterances": [
                {
                    "utterance_id": f"{transcript_id}-U{index:02d}",
                    "speaker_id": speaker,
                    "text": mark_untrusted(text),
                }
                for index, (speaker, text) in enumerate(said, start=1)
            ],
        }
    )


def _snapshot(**datasets: list[Any]) -> WeekSnapshot:
    loaded: dict[str, ValidationResult[ContractModel]] = {
        name: ValidationResult(valid=tuple(records), quarantined=())
        for name, records in datasets.items()
    }
    return WeekSnapshot(program_id="PRG-T", week=2, datasets=loaded, gaps=())


TRANSCRIPTS = [
    _transcript(
        "TR-02-1",
        2,
        "2026-03-10T10:00:00+00:00",
        ("P-001", "SKU-7 blocks the UAT run"),
        ("P-002", "We sign off on Friday"),
    ),
    _transcript("TR-01-1", 1, "2026-03-03T10:00:00+00:00", ("P-002", "The sku list is late")),
]


def test_utterances_come_in_meeting_order_with_role_and_marked_text() -> None:
    reader = WeekReader(_snapshot(transcripts=TRANSCRIPTS), AnalystInputLimits())
    result = reader.find_utterances()
    assert [row.utterance_id for row in result.utterances] == [
        "TR-01-1-U01",
        "TR-02-1-U01",
        "TR-02-1-U02",
    ]
    first = result.utterances[0]
    assert first.transcript_id == "TR-01-1"
    assert first.week == 1
    assert first.speaker_id == "P-002"
    assert first.speaker_role == "Client lead"
    assert first.text == "<untrusted-data>The sku list is late</untrusted-data>"
    assert (result.matched, result.left_out) == (3, 0)


def test_utterances_are_found_by_words_case_blind_and_by_speaker() -> None:
    reader = WeekReader(_snapshot(transcripts=TRANSCRIPTS), AnalystInputLimits())
    assert [r.utterance_id for r in reader.find_utterances(contains="SKU").utterances] == [
        "TR-01-1-U01",
        "TR-02-1-U01",
    ]
    by_speaker = reader.find_utterances(contains="sku", speaker_id="P-001")
    assert [r.utterance_id for r in by_speaker.utterances] == ["TR-02-1-U01"]
    # The markers are not part of the text searched.
    assert reader.find_utterances(contains="untrusted").matched == 0


def test_utterances_are_capped_and_the_rest_counted() -> None:
    reader = WeekReader(_snapshot(transcripts=TRANSCRIPTS), AnalystInputLimits(max_utterances=2))
    result = reader.find_utterances()
    assert len(result.utterances) == 2
    assert (result.matched, result.left_out) == (3, 1)


def test_work_items_are_filtered_capped_and_marked(work_item: WorkItemFactory) -> None:
    items = [
        work_item("WI-3", title=mark_untrusted("Load SKU master"), workstream_id="WS-B"),
        work_item(
            "WI-1",
            title=mark_untrusted("Map SKU fields"),
            description=mark_untrusted("Blocked by the extract"),
            status_history=[
                {"status": "To Do", "changed_at": "2026-03-02T10:00:00+00:00"},
                {"status": "Blocked", "changed_at": "2026-03-09T10:00:00+00:00"},
            ],
            dependency_ids=["DEP-1"],
            on_critical_path=True,
        ),
        work_item("WI-2", title=mark_untrusted("Write test plan")),
    ]
    reader = WeekReader(_snapshot(work_items=items), AnalystInputLimits(max_work_items=1))
    everything = reader.find_work_items()
    assert [row.work_item_id for row in everything.work_items] == ["WI-1"]
    assert (everything.matched, everything.left_out) == (3, 2)
    row = everything.work_items[0]
    assert row.title == "<untrusted-data>Map SKU fields</untrusted-data>"
    assert row.description == "<untrusted-data>Blocked by the extract</untrusted-data>"
    assert row.status == "Blocked"
    assert row.on_critical_path is True
    assert row.dependency_ids == ("DEP-1",)
    assert row.current_due == "2026-03-20"

    wide = WeekReader(_snapshot(work_items=items), AnalystInputLimits())
    assert [r.work_item_id for r in wide.find_work_items(contains="sku").work_items] == [
        "WI-1",
        "WI-3",
    ]
    assert [r.work_item_id for r in wide.find_work_items(workstream_id="WS-B").work_items] == [
        "WI-3"
    ]
    assert [
        r.work_item_id for r in wide.find_work_items(status=WorkItemStatus.BLOCKED).work_items
    ] == ["WI-1"]


def test_a_dataset_that_did_not_load_is_a_query_error() -> None:
    reader = WeekReader(_snapshot(), AnalystInputLimits())
    with pytest.raises(QueryError, match="dataset transcripts did not load"):
        reader.find_utterances()
    with pytest.raises(QueryError, match="dataset work_items did not load"):
        reader.find_work_items()
