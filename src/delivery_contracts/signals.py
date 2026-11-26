"""The Signal contract: what an Analyst proposes and what a numbered Signal holds (FR-11, AD-6).

An Analyst returns a ``SignalProposal``. It carries no ``signal_id``: only domain code assigns
one, so an agent-supplied ``signal_id`` is a validation error. A ``Signal`` is a proposal plus
its code-assigned ``signal_id``. No field names a person or owner; a Speaker ID appears only
inside an utterance Citation, as attribution of what was said.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import AfterValidator, Field, StringConstraints

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel, SourceId, Text, Week

_ONE_TO_999 = r"(?:00[1-9]|0[1-9][0-9]|[1-9][0-9]{2})"

SignalId = Annotated[str, StringConstraints(pattern=rf"^SIG-{_ONE_TO_999}-{_ONE_TO_999}$")]
"""A code-assigned Signal ID ``SIG-<week>-<ordinal>``, each part three digits from 001 to 999."""

FactId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+$")]
"""A computed fact ID: dotted lowercase, at least two segments (``finance.margin_vs_plan``)."""


class WorkItemCitation(ContractModel):
    """Evidence from one Work Item."""

    kind: Literal["work_item"] = "work_item"
    work_item_id: SourceId


class UtteranceCitation(ContractModel):
    """Evidence from one utterance in a Transcript, attributed to its Speaker ID."""

    kind: Literal["utterance"] = "utterance"
    utterance_id: SourceId
    speaker_id: SourceId


class FactCitation(ContractModel):
    """Evidence from one fact computed by code (G-8)."""

    kind: Literal["fact"] = "fact"
    fact_id: FactId


Citation = Annotated[
    WorkItemCitation | UtteranceCitation | FactCitation, Field(discriminator="kind")
]
"""One piece of evidence behind a Signal, told apart by ``kind``."""


def _require_unique_citations(citations: tuple[Citation, ...]) -> tuple[Citation, ...]:
    """Refuse a Citation list that names the same evidence twice."""
    if len(set(citations)) != len(citations):
        msg = "citations must be unique"
        raise ValueError(msg)
    return citations


class SignalProposal(ContractModel):
    """A Signal as an Analyst proposes it: everything except the code-assigned ``signal_id``."""

    category: SignalCategory
    anchors: SignalAnchors
    citations: Annotated[
        tuple[Citation, ...], Field(min_length=1), AfterValidator(_require_unique_citations)
    ]
    week: Week
    level: RiskLevel
    description: Text


class Signal(SignalProposal):
    """A Signal with its ``signal_id``; built only by domain code from a ``SignalProposal``."""

    signal_id: SignalId
