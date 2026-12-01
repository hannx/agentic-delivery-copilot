"""The Risk Analyst's output: RAID entries, anchored ratings and RAG proposals (FR-12).

The analyst proposes a likelihood and an impact (each 1 to 5, or a range of them) and names
the written anchor it applied for each value it gives: ``L1`` to ``L5`` for likelihood and
``I1`` to ``I5`` for impact (the RAID rubric Skill). A range needs the evidence that would
settle it. Everything numeric beyond that (Risk Score, level, the any-5 rule, evidence
strength, Escalation) is computed by code (G-8).
"""

from __future__ import annotations

from enum import StrEnum
from typing import ClassVar, Literal, Self

from pydantic import model_validator

from delivery_contracts.analyst_output import AnalystOutput, Statement
from delivery_contracts.answer_key import (
    RagStatus,
    RagSubjectType,
    SignalAnchors,
    SignalCategory,
)
from delivery_contracts.base import ContractModel, SourceId, Text
from delivery_contracts.program_config import ScaleValue
from delivery_contracts.signals import Citation

LikelihoodAnchorId = Literal["L1", "L2", "L3", "L4", "L5"]
"""A written likelihood anchor of the RAID rubric; the digit is the likelihood it gives."""

ImpactAnchorId = Literal["I1", "I2", "I3", "I4", "I5"]
"""A written impact anchor of the RAID rubric; the digit is the impact it gives."""


class _Rating(ContractModel):
    """A likelihood or impact: one value (``low``) or a range (``low`` to ``high``)."""

    ANCHOR_PREFIX: ClassVar[str]

    low: ScaleValue
    high: ScaleValue | None = None
    """The top of a range; None for a single value."""
    anchors: tuple[str, ...]
    """The anchor applied for each value given: one for a value, one per end of a range."""
    reason: Statement
    settling_evidence: Text | None = None
    """For a range: the evidence that would settle it."""

    @property
    def top(self) -> int:
        """The highest value given."""
        return self.low if self.high is None else self.high

    @property
    def is_range(self) -> bool:
        """Whether the rating spans more than one value."""
        return self.top != self.low

    @model_validator(mode="after")
    def _check_range_and_anchors(self) -> Self:
        """A range is ordered and has settling evidence; anchors match the values given."""
        if self.top < self.low:
            msg = "low must not be above high"
            raise ValueError(msg)
        if self.is_range and self.settling_evidence is None:
            msg = "a range needs the evidence that would settle it"
            raise ValueError(msg)
        if not self.is_range and self.settling_evidence is not None:
            msg = "only a range takes settling evidence"
            raise ValueError(msg)
        expected = [f"{self.ANCHOR_PREFIX}{value}" for value in dict.fromkeys((self.low, self.top))]
        if sorted(self.anchors) != expected:
            msg = f"anchors must be exactly {', '.join(expected)}: one per value given"
            raise ValueError(msg)
        return self


class LikelihoodRating(_Rating):
    """How likely the Risk is, with the likelihood anchor applied for each value."""

    ANCHOR_PREFIX: ClassVar[str] = "L"
    anchors: tuple[LikelihoodAnchorId, ...]


class ImpactRating(_Rating):
    """How much the Risk would cost, with the impact anchor applied for each value."""

    ANCHOR_PREFIX: ClassVar[str] = "I"
    anchors: tuple[ImpactAnchorId, ...]


class RaidType(StrEnum):
    """The kind of RAID entry the analyst proposes."""

    RISK = "Risk"
    ISSUE = "Issue"


class RaidEntryProposal(ContractModel):
    """A Risk (with a likelihood and an impact) or an Issue (already happened, no rating)."""

    raid_type: RaidType
    description: Statement
    anchors: SignalAnchors
    likelihood: LikelihoodRating | None = None
    impact: ImpactRating | None = None

    @property
    def citations(self) -> tuple[Citation, ...]:
        """Every Citation of its description and ratings, each once, in order."""
        statements = [self.description]
        statements += [rating.reason for rating in (self.likelihood, self.impact) if rating]
        return tuple(dict.fromkeys(c for statement in statements for c in statement.citations))

    @model_validator(mode="after")
    def _check_ratings_and_citations(self) -> Self:
        """A Risk has both ratings, an Issue none; each cites at least one source."""
        rated = (self.likelihood, self.impact)
        if self.raid_type is RaidType.RISK and None in rated:
            msg = "a Risk needs a likelihood and an impact"
            raise ValueError(msg)
        if self.raid_type is RaidType.ISSUE and rated != (None, None):
            msg = "an Issue takes no likelihood or impact"
            raise ValueError(msg)
        if not self.citations:
            msg = f"a{'n' if self.raid_type is RaidType.ISSUE else ''} {self.raid_type.value}"
            msg += " needs at least one Citation"
            raise ValueError(msg)
        return self


class RagStatusProposal(ContractModel):
    """The RAG Status the analyst proposes for a Workstream or a Milestone, and why."""

    subject_type: RagSubjectType
    subject_id: SourceId
    status: RagStatus
    reason: Statement


class RiskAnalystOutput(AnalystOutput):
    """The Risk Analyst's output: RAID entries, RAG proposals and category 5 Signals."""

    raid_entries: tuple[RaidEntryProposal, ...] = ()
    rag_statuses: tuple[RagStatusProposal, ...] = ()

    @model_validator(mode="after")
    def _check_signals_and_rag_subjects(self) -> Self:
        """Every Signal is category 5; each RAG subject appears once."""
        if any(s.category is not SignalCategory.RISK_AND_STATUS for s in self.signals):
            msg = "Risk Analyst Signals must be category 5"
            raise ValueError(msg)
        subjects = [(rag.subject_type, rag.subject_id) for rag in self.rag_statuses]
        if len(set(subjects)) != len(subjects):
            msg = "one RAG Status per subject"
            raise ValueError(msg)
        return self
