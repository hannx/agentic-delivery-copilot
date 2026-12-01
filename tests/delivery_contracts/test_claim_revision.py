"""The claim revision output: each revised Claim at its location (Story 3.9)."""

from __future__ import annotations

import pytest
from pydantic import ValidationError

from delivery_contracts.claim_revision import ClaimRevisionOutput, RevisedClaim
from delivery_contracts.signals import UtteranceCitation


def test_a_revision_names_its_location_text_and_citations() -> None:
    output = ClaimRevisionOutput.model_validate(
        {
            "claims": [
                {
                    "location": "raid_entries[0].description",
                    "text": "It was said",
                    "citations": [
                        {"kind": "utterance", "utterance_id": "TR-07-3-U06", "speaker_id": "P-018"}
                    ],
                }
            ]
        }
    )
    [claim] = output.claims
    assert claim.citations == (UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="P-018"),)
    assert ClaimRevisionOutput().claims == ()


@pytest.mark.parametrize(
    "raw",
    [
        {"location": "a", "text": " "},
        {"location": "a", "text": "x", "basis": "fact"},  # the basis label is code's to keep
        {
            "location": "a",
            "text": "x",
            "citations": [{"kind": "fact", "fact_id": "a.b"}, {"kind": "fact", "fact_id": "a.b"}],
        },
    ],
)
def test_blank_text_a_basis_or_a_repeated_citation_is_refused(raw: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        RevisedClaim.model_validate(raw)
