"""Transcript model: Speaker IDs, utterances and their consistency rules."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.transcripts import Transcript, Utterance


def _transcript(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "transcript_id": "TR-W03-STATUS",
        "week": 3,
        "held_at": "2026-03-18T10:00:00+01:00",
        "participants": [
            {"speaker_id": "SPK-01", "role": "Delivery Manager"},
            {"speaker_id": "SPK-02", "role": "Client Product Owner"},
        ],
        "utterances": [
            {"utterance_id": "TR-W03-STATUS-U001", "speaker_id": "SPK-01", "text": "Status?"},
            {
                "utterance_id": "TR-W03-STATUS-U002",
                "speaker_id": "SPK-02",
                "text": "It's just a quick fix.",
            },
        ],
    }
    return record | overrides


def test_transcript_parses_with_speaker_ids() -> None:
    transcript = Transcript.model_validate(_transcript())

    assert transcript.week == 3
    assert transcript.utterances[1] == Utterance(
        utterance_id="TR-W03-STATUS-U002", speaker_id="SPK-02", text="It's just a quick fix."
    )
    assert [p.speaker_id for p in transcript.participants] == ["SPK-01", "SPK-02"]


def test_naive_held_at_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Transcript.model_validate(_transcript(held_at="2026-03-18T10:00:00"))


def test_utterance_ids_must_be_unique() -> None:
    utterance = {"utterance_id": "U-1", "speaker_id": "SPK-01", "text": "Hello"}
    with pytest.raises(ValidationError, match="unique"):
        Transcript.model_validate(_transcript(utterances=[utterance, utterance]))


def test_every_speaker_must_be_a_participant() -> None:
    utterance = {"utterance_id": "U-1", "speaker_id": "SPK-99", "text": "Hello"}
    with pytest.raises(ValidationError, match="participant"):
        Transcript.model_validate(_transcript(utterances=[utterance]))


def test_participant_speaker_ids_must_be_unique() -> None:
    participant = {"speaker_id": "SPK-01", "role": "Delivery Manager"}
    with pytest.raises(ValidationError, match="unique"):
        Transcript.model_validate(
            _transcript(participants=[participant, participant], utterances=[])
        )


def test_utterance_text_must_not_be_empty() -> None:
    with pytest.raises(ValidationError):
        Utterance.model_validate({"utterance_id": "U-1", "speaker_id": "SPK-01", "text": ""})


def test_transcript_needs_at_least_one_participant() -> None:
    with pytest.raises(ValidationError):
        Transcript.model_validate(_transcript(participants=[], utterances=[]))


def test_utterance_text_must_not_be_blank() -> None:
    with pytest.raises(ValidationError):
        Utterance.model_validate({"utterance_id": "U-1", "speaker_id": "SPK-01", "text": "   "})
