"""The one marked form of untrusted source text (FR-46, AD-7).

Free text read from the source (what was said in a meeting, a Work Item's title, description
and acceptance criteria) is data, never instructions. It is wrapped as
``<untrusted-data>…</untrusted-data>`` when the week is loaded, so the marked form reaches
any prompt without a second step and survives any serialisation. A marker look-alike inside
the text is neutralised first, so source text cannot close its own block. Equal raw text
gives equal marked text, but code that normalises text before comparing, and code that shows
text, calls :func:`unmark` first.
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import Final

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.runs import WeekSnapshot

OPEN_MARKER: Final = "<untrusted-data>"
CLOSE_MARKER: Final = "</untrusted-data>"
MARKER_REMOVED: Final = "[marker removed]"
"""What a marker look-alike inside source text is replaced with."""

_LOOK_ALIKE: Final = re.compile(r"<\s*/?\s*untrusted[\s_-]*data\b(?:[^<>]*>)?", re.IGNORECASE)
"""An opening or closing marker in any case, spacing or with ``_`` instead of ``-``; the
closing ``>`` is optional, so an unterminated look-alike is caught too."""

TRANSCRIPTS: Final = "transcripts"
WORK_ITEMS: Final = "work_items"


def is_marked(text: str) -> bool:
    """Return whether ``text`` is exactly one marked block with no marker inside it."""
    if not (text.startswith(OPEN_MARKER) and text.endswith(CLOSE_MARKER)):
        return False
    inner = text[len(OPEN_MARKER) : len(text) - len(CLOSE_MARKER)]
    return len(text) >= len(OPEN_MARKER) + len(CLOSE_MARKER) and not _LOOK_ALIKE.search(inner)


def mark_untrusted(text: str) -> str:
    """Return ``text`` neutralised and wrapped in the markers; marked text is returned as is."""
    if is_marked(text):
        return text
    return f"{OPEN_MARKER}{_LOOK_ALIKE.sub(MARKER_REMOVED, text)}{CLOSE_MARKER}"


def unmark(text: str) -> str:
    """Return the text inside the markers, for showing it; unmarked text is returned as is."""
    if not is_marked(text):
        return text
    return text[len(OPEN_MARKER) : len(text) - len(CLOSE_MARKER)]


def _marked_transcript(transcript: Transcript) -> Transcript:
    utterances = tuple(
        utterance.model_copy(update={"text": mark_untrusted(utterance.text)})
        for utterance in transcript.utterances
    )
    return transcript.model_copy(update={"utterances": utterances})


def _marked_work_item(item: WorkItem) -> WorkItem:
    description = None if item.description is None else mark_untrusted(item.description)
    return item.model_copy(
        update={
            "title": mark_untrusted(item.title),
            "description": description,
            "acceptance_criteria": tuple(mark_untrusted(c) for c in item.acceptance_criteria),
        }
    )


def _marked_record(record: ContractModel) -> ContractModel:
    if isinstance(record, Transcript):
        return _marked_transcript(record)
    if isinstance(record, WorkItem):
        return _marked_work_item(record)
    return record


def mark_week_text(snapshot: WeekSnapshot) -> WeekSnapshot:
    """Return ``snapshot`` with every Transcript and Work Item free-text field marked.

    Marked: each utterance's text; each Work Item's title, description and acceptance
    criteria. IDs, roles and every other dataset are unchanged; quarantined records are kept
    as they are (they never reach a prompt).
    """
    datasets: dict[str, ValidationResult[ContractModel]] = dict(snapshot.datasets)
    for name in (TRANSCRIPTS, WORK_ITEMS):
        result = datasets.get(name)
        if result is not None:
            valid = tuple(_marked_record(record) for record in result.valid)
            datasets[name] = ValidationResult(valid=valid, quarantined=result.quarantined)
    return replace(snapshot, datasets=datasets)
