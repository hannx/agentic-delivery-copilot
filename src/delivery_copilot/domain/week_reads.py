"""Week reads for the Follow-up subagents: utterances and Work Items of the stored week.

The Transcript reader and the Work Item reader (Story 6.2) read the week through these
functions, never the whole week: each read is capped by the Program config's analyst input
limits (NFR-7) and says how many records matched and how many it left out. Source text comes
back in its marked form (FR-46): searches compare the unmarked text, case-blind, but every
text returned keeps its ``<untrusted-data>`` markers. A read registers no fact and computes no
number (G-8); a dataset that did not load is a :class:`QueryError` with a fixed message.
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.base import ContractModel
from delivery_contracts.program_config import AnalystInputLimits
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem, WorkItemStatus
from delivery_copilot.domain.queries import QueryError
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import unmark

TRANSCRIPTS: Final = "transcripts"
WORK_ITEMS: Final = "work_items"


class UtteranceRow(ContractModel):
    """One utterance: where and when it was said, who said it, and its marked text."""

    transcript_id: str
    week: int
    held_at: str
    utterance_id: str
    speaker_id: str
    speaker_role: str
    text: str


class UtteranceReadResult(ContractModel):
    """The utterances found, at most the cap, and how many matched and were left out."""

    utterances: tuple[UtteranceRow, ...]
    matched: int
    left_out: int


class WorkItemRow(ContractModel):
    """One Work Item as a reader sees it: IDs, status, dates and its marked text."""

    work_item_id: str
    workstream_id: str
    title: str
    type: str
    status: str
    owner_role: str
    on_critical_path: bool
    baseline_due: str
    current_due: str
    dependency_ids: tuple[str, ...]
    description: str | None


class WorkItemReadResult(ContractModel):
    """The Work Items found, at most the cap, and how many matched and were left out."""

    work_items: tuple[WorkItemRow, ...]
    matched: int
    left_out: int


def _contains(text: str | None, words: str | None) -> bool:
    if words is None:
        return True
    return text is not None and words.casefold() in unmark(text).casefold()


class WeekReader:
    """Reads utterances and Work Items of one loaded week, capped by the input limits."""

    def __init__(self, snapshot: WeekSnapshot, limits: AnalystInputLimits) -> None:
        """Read ``snapshot``, returning at most ``limits`` records per read."""
        self._snapshot = snapshot
        self._limits = limits

    def _records[M: ContractModel](self, dataset: str, model: type[M]) -> tuple[M, ...]:
        result = self._snapshot.datasets.get(dataset)
        if result is None:
            msg = f"dataset {dataset} did not load"
            raise QueryError(msg)
        return tuple(record for record in result.valid if isinstance(record, model))

    def find_utterances(
        self, *, contains: str | None = None, speaker_id: str | None = None
    ) -> UtteranceReadResult:
        """Return the utterances holding ``contains`` and said by ``speaker_id``, in order.

        Meetings come in the order they were held; each meeting's utterances in its order.

        Raises:
            QueryError: If the Transcripts did not load.
        """
        transcripts = sorted(
            self._records(TRANSCRIPTS, Transcript),
            key=lambda transcript: (transcript.held_at, transcript.transcript_id),
        )
        found: list[UtteranceRow] = []
        for transcript in transcripts:
            roles = {p.speaker_id: p.role for p in transcript.participants}
            found += [
                UtteranceRow(
                    transcript_id=transcript.transcript_id,
                    week=transcript.week,
                    held_at=transcript.held_at.isoformat(),
                    utterance_id=said.utterance_id,
                    speaker_id=said.speaker_id,
                    speaker_role=roles.get(said.speaker_id, ""),
                    text=said.text,
                )
                for said in transcript.utterances
                if _contains(said.text, contains)
                and (speaker_id is None or said.speaker_id == speaker_id)
            ]
        cap = self._limits.max_utterances
        return UtteranceReadResult(
            utterances=tuple(found[:cap]), matched=len(found), left_out=max(len(found) - cap, 0)
        )

    def find_work_items(
        self,
        *,
        contains: str | None = None,
        workstream_id: str | None = None,
        status: WorkItemStatus | None = None,
    ) -> WorkItemReadResult:
        """Return the Work Items matching every filter given, by Work Item ID.

        ``contains`` is looked for in the title and the description; ``status`` is the latest.

        Raises:
            QueryError: If the Work Items did not load.
        """
        items = sorted(self._records(WORK_ITEMS, WorkItem), key=lambda item: item.work_item_id)
        found = [
            item
            for item in items
            if (_contains(item.title, contains) or _contains(item.description, contains))
            and (workstream_id is None or item.workstream_id == workstream_id)
            and (status is None or item.status_history[-1].status == status)
        ]
        cap = self._limits.max_work_items
        return WorkItemReadResult(
            work_items=tuple(_work_item_row(item) for item in found[:cap]),
            matched=len(found),
            left_out=max(len(found) - cap, 0),
        )


def _work_item_row(item: WorkItem) -> WorkItemRow:
    return WorkItemRow(
        work_item_id=item.work_item_id,
        workstream_id=item.workstream_id,
        title=item.title,
        type=item.type.value,
        status=item.status_history[-1].status.value,
        owner_role=item.owner_role,
        on_critical_path=item.on_critical_path,
        baseline_due=item.baseline_due.isoformat(),
        current_due=item.current_due.isoformat(),
        dependency_ids=item.dependency_ids,
        description=item.description,
    )
