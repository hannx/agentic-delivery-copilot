"""ID collisions: two records of one entity type with the same ID stop the run.

An ID collision is not a duplicate Work Item (which has its own ID and is a data defect):
it is two records that claim one identity, so later code could silently let one overwrite
the other. The check runs right after the week is loaded, before any compute step or run
folder, and stops the run with one clear error (owner decision 2026-11-30).
"""

from __future__ import annotations

import logging
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Final

from delivery_contracts.transcripts import Transcript
from delivery_copilot.domain.errors import CopilotError
from delivery_copilot.domain.runs import WeekSnapshot

logger = logging.getLogger(__name__)

ENTITY_ID_FIELDS: Final[Mapping[str, str]] = {
    "workstreams": "workstream_id",
    "people": "person_id",
    "work_items": "work_item_id",
    "milestones": "milestone_id",
    "contingency_drawdowns": "drawdown_id",
    "change_requests": "change_request_id",
    "master_data_tables": "table_id",
    "skus": "sku_id",
    "uat_scenarios": "scenario_id",
    "assumptions": "assumption_id",
    "dependencies": "dependency_id",
    "transcripts": "transcript_id",
}
"""Each dataset whose records have their own ID, with the field that holds it, in check order."""

UTTERANCES: Final = "utterances"
"""Entity type name of utterances, whose IDs must be unique across all Transcripts."""


class IdCollisionError(CopilotError):
    """Two records of one entity type share an ID; the run stops before computing anything."""


def _first_collision(ids: Iterable[str]) -> tuple[str, int] | None:
    counts = Counter(ids)
    return next(((key, count) for key, count in counts.items() if count > 1), None)


def _raise_on_collision(entity_type: str, ids: Iterable[str]) -> None:
    found = _first_collision(ids)
    if found is not None:
        identifier, count = found
        logger.warning(  # no ID in the log: person IDs may be among them (FR-43)
            "ID collision in %s: %d records share one ID",
            entity_type,
            count,
            extra={"entity_type": entity_type, "record_count": count},
        )
        msg = f"ID collision: {count} {entity_type} records share ID {identifier}"
        raise IdCollisionError(msg)


def check_id_collisions(snapshot: WeekSnapshot) -> None:
    """Stop the run if two valid records of one entity type in the week share an ID.

    Datasets that did not load are not checked. Utterance IDs are checked across all
    Transcripts, after the Transcript IDs.

    Raises:
        IdCollisionError: Naming the entity type and the first colliding ID.
    """
    for dataset, field_name in ENTITY_ID_FIELDS.items():
        result = snapshot.datasets.get(dataset)
        if result is not None:
            _raise_on_collision(
                dataset, (str(getattr(record, field_name)) for record in result.valid)
            )
    transcripts = snapshot.datasets.get("transcripts")
    if transcripts is not None:
        utterance_ids = (
            utterance.utterance_id
            for transcript in transcripts.valid
            if isinstance(transcript, Transcript)
            for utterance in transcript.utterances
        )
        _raise_on_collision(UTTERANCES, utterance_ids)
