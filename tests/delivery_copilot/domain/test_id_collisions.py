"""ID collisions: two records of one entity type with the same ID stop the run (AMO blueprint)."""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import UTC, date, datetime
from typing import Any

import pytest

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program import Person, Program
from delivery_contracts.source import DATASET_MODELS, OBJECT_DATASETS
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.id_collisions import (
    ENTITY_ID_FIELDS,
    UTTERANCES,
    IdCollisionError,
    check_id_collisions,
)
from delivery_copilot.domain.runs import WeekSnapshot

WorkItemFactory = Callable[..., WorkItem]
PROGRAM = Program(program_id="PRG-ERP", name="Test Program", start_date=date(2026, 3, 2), weeks=10)


def _snapshot(**datasets: tuple[ContractModel, ...]) -> WeekSnapshot:
    loaded: dict[str, ValidationResult[ContractModel]] = {
        "program": ValidationResult(valid=(PROGRAM,), quarantined=()),
    }
    for name, records in datasets.items():
        loaded[name] = ValidationResult(valid=records, quarantined=())
    return WeekSnapshot(program_id="PRG-ERP", week=3, datasets=loaded, gaps=())


def _person(person_id: str) -> Person:
    return Person(person_id=person_id, display_name="Test Person", role="Developer")


def _transcript(transcript_id: str, *utterance_ids: str) -> Transcript:
    raw: dict[str, Any] = {
        "transcript_id": transcript_id,
        "week": 3,
        "held_at": datetime(2026, 3, 16, 10, tzinfo=UTC).isoformat(),
        "participants": [{"speaker_id": "SPK-1", "role": "PM"}],
        "utterances": [
            {"utterance_id": u, "speaker_id": "SPK-1", "text": "Fine."} for u in utterance_ids
        ],
    }
    return Transcript.model_validate(raw)


NATURAL_KEY_DATASETS = frozenset(
    {"staffing", "rate_card", "planned_value", "workstream_budgets", "milestone_payments"}
)
"""List datasets whose records have no ID of their own (keyed by week, role, Work Item...)."""


def test_every_list_dataset_is_checked_or_known_to_have_a_natural_key() -> None:
    for dataset in DATASET_MODELS:
        if dataset in OBJECT_DATASETS:
            continue
        assert (dataset in ENTITY_ID_FIELDS) != (dataset in NATURAL_KEY_DATASETS), dataset


def test_every_checked_field_exists_on_its_model() -> None:
    for dataset, field_name in ENTITY_ID_FIELDS.items():
        assert dataset not in OBJECT_DATASETS
        assert field_name in DATASET_MODELS[dataset].model_fields, dataset
    assert UTTERANCES == "utterances"


def test_collision_is_an_error_the_dm_sees() -> None:
    assert issubclass(IdCollisionError, CopilotError)


def test_distinct_ids_pass(work_item: WorkItemFactory) -> None:
    snapshot = _snapshot(
        work_items=(work_item("SCM-001"), work_item("SCM-002")),
        people=(_person("P-1"), _person("P-2")),
    )
    check_id_collisions(snapshot)


def test_two_work_items_with_one_id_stop_the_run(work_item: WorkItemFactory) -> None:
    snapshot = _snapshot(
        work_items=(work_item("SCM-001"), work_item("SCM-002"), work_item("SCM-001"))
    )
    with pytest.raises(IdCollisionError) as raised:
        check_id_collisions(snapshot)
    assert str(raised.value) == "ID collision: 2 work_items records share ID SCM-001"


def test_a_duplicate_work_item_with_its_own_id_is_not_a_collision(
    work_item: WorkItemFactory,
) -> None:
    same = {"title": "Same", "acceptance_criteria": ["Same"]}
    check_id_collisions(_snapshot(work_items=(work_item("A-1", **same), work_item("A-2", **same))))


def test_one_id_in_two_entity_types_is_not_a_collision(work_item: WorkItemFactory) -> None:
    check_id_collisions(_snapshot(work_items=(work_item("X-1"),), people=(_person("X-1"),)))


def test_people_collisions_are_found() -> None:
    snapshot = _snapshot(people=(_person("P-1"), _person("P-1"), _person("P-1")))
    with pytest.raises(IdCollisionError, match=r"^ID collision: 3 people records share ID P-1$"):
        check_id_collisions(snapshot)


def test_utterance_ids_must_be_unique_across_transcripts() -> None:
    snapshot = _snapshot(transcripts=(_transcript("T-1", "U-1", "U-2"), _transcript("T-2", "U-2")))
    with pytest.raises(IdCollisionError, match=r"2 utterances records share ID U-2$"):
        check_id_collisions(snapshot)


def test_transcript_collisions_come_before_utterance_collisions() -> None:
    snapshot = _snapshot(transcripts=(_transcript("T-1", "U-1"), _transcript("T-1", "U-1")))
    with pytest.raises(IdCollisionError, match=r"2 transcripts records share ID T-1$"):
        check_id_collisions(snapshot)


def test_missing_datasets_are_not_checked() -> None:
    check_id_collisions(_snapshot())


def test_a_collision_is_logged_without_its_id(caplog: pytest.LogCaptureFixture) -> None:
    snapshot = _snapshot(people=(_person("P-1"), _person("P-1")))
    with caplog.at_level(logging.WARNING), pytest.raises(IdCollisionError):
        check_id_collisions(snapshot)
    [entry] = caplog.records
    assert entry.levelno == logging.WARNING
    assert (getattr(entry, "entity_type", None), getattr(entry, "record_count", None)) == (
        "people",
        2,
    )
    assert "P-1" not in entry.getMessage()
    assert all("P-1" not in str(value) for value in vars(entry).values())
