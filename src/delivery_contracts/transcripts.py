"""Meeting Transcripts whose utterances each carry a Speaker ID."""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import AwareDatetime, Field, model_validator

from delivery_contracts.base import ContractModel, SourceId, Text, Week


class Participant(ContractModel):
    """A meeting participant, identified by Speaker ID."""

    speaker_id: SourceId
    role: Text


class Utterance(ContractModel):
    """One thing said in a meeting, attributed to a Speaker ID."""

    utterance_id: SourceId
    speaker_id: SourceId
    text: Text


class Transcript(ContractModel):
    """A text record of one meeting."""

    transcript_id: SourceId
    week: Week
    held_at: AwareDatetime
    participants: Annotated[tuple[Participant, ...], Field(min_length=1)]
    utterances: tuple[Utterance, ...]

    @model_validator(mode="after")
    def _check_speakers_and_ids(self) -> Self:
        """Speaker IDs and utterance IDs are unique; every speaker is a participant."""
        speaker_ids = [participant.speaker_id for participant in self.participants]
        if len(set(speaker_ids)) != len(speaker_ids):
            msg = "participant Speaker IDs must be unique"
            raise ValueError(msg)
        utterance_ids = [utterance.utterance_id for utterance in self.utterances]
        if len(set(utterance_ids)) != len(utterance_ids):
            msg = "utterance IDs must be unique"
            raise ValueError(msg)
        if any(utterance.speaker_id not in speaker_ids for utterance in self.utterances):
            msg = "every utterance Speaker ID must be a participant"
            raise ValueError(msg)
        return self
