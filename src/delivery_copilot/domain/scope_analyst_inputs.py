"""Select and render the Scope Analyst's inputs: relevant records only (NFR-7, FR-16).

Code, not the model, decides what the analyst reads:

- the reopened Work Items found by code (:func:`reopened_work_items`), with their
  acceptance criteria, requirement links and description, never their hours;
- the other Work Items named in this week's utterances, by ID or by title, most named first;
- this week's utterances with their Speaker ID and role, those naming a selected record first;
- the approved Change Requests, by ID and marked title only, so the analyst does not
  propose work the client already agreed to.

Work Items and utterances are capped by the Program config's analyst input limits, and the
analyst is told how many were left out and which datasets did not load. Source text keeps
its marked ``<untrusted-data>`` form. The whole is one JSON document.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterable, Mapping
from typing import Final

from delivery_contracts.base import ContractModel
from delivery_contracts.finance import ApprovedChangeRequest
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.data_defects import ReopenedWorkItem, reopened_work_items
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import mark_untrusted, unmark

INPUT_DATASETS: Final = ("program", "work_items", "transcripts", "change_requests")
"""Source datasets the Scope Analyst's inputs are selected from."""

_ID_TOKEN: Final = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
"""A word or a hyphenated record ID such as ``FIN-481``."""

type Json = dict[str, object]
"""One JSON object of the document."""


def _records[M: ContractModel](snapshot: WeekSnapshot, name: str, model: type[M]) -> list[M]:
    result = snapshot.datasets.get(name)
    if result is None:
        return []
    return [record for record in result.valid if isinstance(record, model)]


def _normalised(text: str) -> str:
    """Casefold and collapse whitespace of the unmarked text."""
    return " ".join(unmark(text).casefold().split())


def _says(said: str, phrase: str) -> bool:
    """Whether ``said`` holds ``phrase`` as whole words, never inside a longer word."""
    return re.search(rf"(?<!\w){re.escape(phrase)}(?!\w)", said) is not None


def _named(text: str, items: Mapping[str, WorkItem]) -> frozenset[str]:
    """The Work Items the text names, by ID as a whole token or by its whole title."""
    by_id = set(_ID_TOKEN.findall(unmark(text))) & items.keys()
    said = _normalised(text)
    by_title = {
        work_item_id
        for work_item_id, item in items.items()
        if (title := _normalised(item.title)) and _says(said, title)
    }
    return frozenset(by_id | by_title)


def _this_weeks_utterances(transcripts: Iterable[Transcript], week: int) -> list[Json]:
    """This week's utterances in time order, each with its Speaker ID and role."""
    this_week = sorted(
        (transcript for transcript in transcripts if transcript.week == week),
        key=lambda transcript: (transcript.held_at, transcript.transcript_id),
    )
    found: list[Json] = []
    for transcript in this_week:
        roles = {p.speaker_id: p.role for p in transcript.participants}
        found += [
            {
                "transcript_id": transcript.transcript_id,
                "utterance_id": utterance.utterance_id,
                "speaker_id": utterance.speaker_id,
                "speaker_role": roles[utterance.speaker_id],
                "text": utterance.text,
            }
            for utterance in transcript.utterances
        ]
    return found


def _reopened(item: ReopenedWorkItem, source: WorkItem) -> Json:
    return {
        "work_item_id": item.work_item_id,
        "workstream_id": item.workstream_id,
        "title": item.title,
        "delivered_week": item.delivered_week,
        "reopen_weeks": list(item.reopen_weeks),
        "current_status": item.current_status.value,
        "acceptance_criteria": list(item.acceptance_criteria),
        "requirement_links": list(source.requirement_links),
        "description": item.description,
    }


def _work_item(item: WorkItem) -> Json:
    return {
        "work_item_id": item.work_item_id,
        "workstream_id": item.workstream_id,
        "title": item.title,
        "type": item.type.value,
        "status": item.status_history[-1].status.value,
        "acceptance_criteria": list(item.acceptance_criteria),
        "requirement_links": list(item.requirement_links),
        "description": item.description,
    }


def _reopened_items(snapshot: WeekSnapshot, items: Mapping[str, WorkItem]) -> list[Json]:
    programs = _records(snapshot, "program", Program)
    if not programs:
        return []
    found = reopened_work_items(items.values(), programs[0].start_date)
    return [_reopened(item, items[item.work_item_id]) for item in found]


def _named_work_items(
    utterances: Iterable[Json], items: Mapping[str, WorkItem], limit: int
) -> tuple[list[WorkItem], int]:
    """The Work Items named in the utterances, the most named first, up to ``limit``."""
    mentions: Counter[str] = Counter()
    for utterance in utterances:
        mentions.update(_named(str(utterance["text"]), items))
    ranked = sorted(mentions, key=lambda work_item_id: (-mentions[work_item_id], work_item_id))
    return [items[work_item_id] for work_item_id in ranked[:limit]], max(len(ranked) - limit, 0)


def _ranked_utterances(
    utterances: list[Json], selected: Mapping[str, WorkItem], limit: int
) -> tuple[list[Json], int]:
    """Utterances naming a selected Work Item first, each group in time order, up to ``limit``."""
    ranked = sorted(utterances, key=lambda u: not _named(str(u["text"]), selected))
    return ranked[:limit], max(len(ranked) - limit, 0)


def select_scope_analyst_inputs(snapshot: WeekSnapshot, config: ProgramConfig) -> Json:
    """Return the records the Scope Analyst reads this week, as one JSON-ready object."""
    limits = config.analyst_inputs
    items = {item.work_item_id: item for item in _records(snapshot, "work_items", WorkItem)}
    reopened = _reopened_items(snapshot, items)
    reopened_ids = {str(item["work_item_id"]) for item in reopened}
    others = {key: item for key, item in items.items() if key not in reopened_ids}
    utterances = _this_weeks_utterances(
        _records(snapshot, "transcripts", Transcript), snapshot.week
    )
    named, omitted_items = _named_work_items(utterances, others, limits.max_work_items)
    selected = {
        **{item.work_item_id: item for item in named},
        **{key: items[key] for key in reopened_ids},
    }
    kept, omitted_utterances = _ranked_utterances(utterances, selected, limits.max_utterances)
    return {
        "program_id": config.program_id,
        "week": snapshot.week,
        "reopened_work_items": reopened,
        "work_items": [_work_item(item) for item in named],
        "utterances": kept,
        "approved_change_requests": [
            {"change_request_id": change.change_request_id, "title": mark_untrusted(change.title)}
            for change in _records(snapshot, "change_requests", ApprovedChangeRequest)
        ],
        "omitted": {"work_items": omitted_items, "utterances": omitted_utterances},
        "missing_datasets": [name for name in INPUT_DATASETS if name not in snapshot.datasets],
    }


def render_scope_analyst_inputs(inputs: Json) -> str:
    """Return the inputs as the user prompt: one indented JSON document, keys in order."""
    return json.dumps(inputs, indent=2, ensure_ascii=False)
