"""Meeting Transcripts with Speaker IDs and planted traps (FR-3), drawn from committed lines.

:func:`plan_transcripts` runs last in ``build_program``, on the same seeded random source, so
every earlier draw keeps its place. It first draws the planted items
(:mod:`~mcp_delivery_data.transcripts.planted`), then four meetings a week
(:mod:`~mcp_delivery_data.transcripts.meetings`). Speaker IDs are Person IDs. No LLM is
involved: every line comes from :mod:`~mcp_delivery_data.transcripts.lines`.
"""

from __future__ import annotations

import json
import random
from collections.abc import Sequence
from dataclasses import dataclass

from delivery_contracts.transcripts import Transcript
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.storylines import StorylinePlan
from mcp_delivery_data.structure import ProgramStructure
from mcp_delivery_data.transcripts.lines import (
    INJECTION_KEYWORDS,
    SCOPE_CREEP_PHRASES,
    TAX_API_QUOTE,
)
from mcp_delivery_data.transcripts.meetings import (
    Cast,
    Tracker,
    TranscriptPlantingError,
    draft_meetings,
)
from mcp_delivery_data.transcripts.planted import (
    CONTRADICTION_TAG,
    DECOY_TAG,
    INJECTION_TAG,
    QUOTE_TAG,
    SCOPE_LEAD_TAG,
    SCOPE_PHRASE_TAG,
    draw_plants,
    planted_work_item_ids,
)

__all__ = [
    "INJECTION_KEYWORDS",
    "SCOPE_CREEP_PHRASES",
    "TAX_API_QUOTE",
    "TranscriptPlan",
    "TranscriptPlantingError",
    "plan_transcripts",
    "render_transcripts",
    "transcripts_json",
]


@dataclass(frozen=True)
class TranscriptPlan:
    """Every meeting of the Program, and the utterances that hold each planted item."""

    weeks: int
    transcripts: tuple[Transcript, ...]
    scope_creep_lead_ids: tuple[str, ...]
    scope_creep_phrase_ids: tuple[str, ...]
    """SL-3's phrases: the start week's first, then the next week's."""
    tax_decoy_id: str
    tax_quote_id: str
    contradiction_id: str
    contradiction_work_item_id: str
    injection_ids: tuple[str, ...]

    @property
    def planted_ids(self) -> frozenset[str]:
        """Every planted utterance; all others are background lines."""
        return frozenset(
            (
                *self.scope_creep_lead_ids,
                *self.scope_creep_phrase_ids,
                self.tax_decoy_id,
                self.tax_quote_id,
                self.contradiction_id,
                *self.injection_ids,
            )
        )


def plan_transcripts(
    structure: ProgramStructure,
    calendar: ProgramCalendar,
    storylines: StorylinePlan,
    rng: random.Random,
) -> TranscriptPlan:
    """Draw the planted items, then four meetings a week, and number every utterance.

    Raises:
        TranscriptPlantingError: If a planted item or a meeting has no candidate.
    """
    weeks = structure.program.weeks
    cast = Cast(structure)
    tracker = Tracker(
        plans=storylines.work_item_plans,
        excluded=planted_work_item_ids(storylines),
        calendar=calendar,
    )
    plants = draw_plants(cast, tracker, storylines, weeks, rng)
    transcripts: list[Transcript] = []
    tags: dict[str, str] = {}
    for week in range(1, weeks + 1):
        for number, draft in draft_meetings(cast, tracker, week, rng).items():
            draft.planted.extend(plants.lines.get((week, number), ()))
            transcript, found = draft.transcript(cast)
            transcripts.append(transcript)
            tags.update(found)
    phrases = len(SCOPE_CREEP_PHRASES)
    return TranscriptPlan(
        weeks=weeks,
        transcripts=tuple(transcripts),
        scope_creep_lead_ids=tuple(tags[SCOPE_LEAD_TAG.format(i)] for i in range(phrases)),
        scope_creep_phrase_ids=tuple(tags[SCOPE_PHRASE_TAG.format(i)] for i in range(phrases)),
        tax_decoy_id=tags[DECOY_TAG],
        tax_quote_id=tags[QUOTE_TAG],
        contradiction_id=tags[CONTRADICTION_TAG],
        contradiction_work_item_id=plants.contradiction_work_item_id,
        injection_ids=tuple(tags[INJECTION_TAG.format(i)] for i in range(plants.injection_count)),
    )


def render_transcripts(plan: TranscriptPlan, week: int) -> tuple[Transcript, ...]:
    """Every meeting held in weeks 1..``week``, in ID order.

    Raises:
        ValueError: If ``week`` is outside the Program.
    """
    if not 1 <= week <= plan.weeks:
        msg = f"week must be within the Program (1-{plan.weeks}), got {week}"
        raise ValueError(msg)
    held = (t for t in plan.transcripts if t.week <= week)
    return tuple(sorted(held, key=lambda t: t.transcript_id))


def transcripts_json(transcripts: Sequence[Transcript]) -> str:
    """Stable JSON of Transcripts, as the generator writes ``transcripts.json``."""
    data = [transcript.model_dump(mode="json") for transcript in transcripts]
    return json.dumps(data, sort_keys=True, indent=2) + "\n"
