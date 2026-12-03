"""The Pack writer's two structured outputs: the core slides, then the rest (Story 5.3).

The Pack writer drafts the SteerCo Pack in two calls so the stop rule holds (PRD §6.0): the
first returns the core (:class:`PackCoreOutput`: Executive summary, Decisions with a detail
note per decision, Milestones, Risks, Change requests, and the Cover and Agenda notes), a
complete draft on its own; the second returns the rest (:class:`PackRestOutput`: Budget,
Actions and Appendix), which can fail or be cut without rework. Code assembles the
:class:`~delivery_contracts.steerco_pack.SteercoPack` from both and adds what the model
never writes: the previous actions (from state) and the Benefits and KPIs placeholder. No
field holds a number, a RAG Status, a Risk Score or a CR Candidate status (G-8).
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import Field, model_validator

from delivery_contracts.base import ContractModel, Text
from delivery_contracts.steerco_pack import (
    BudgetSection,
    ChangeRequestRow,
    ClaimSlide,
    Decision,
    ExecutiveSummary,
    MilestoneSection,
    PackClaim,
    RiskSection,
)

NoteSentences = Annotated[tuple[Text, ...], Field(min_length=1, max_length=3)]
"""The presenting notes of one slide: 1 to 3 sentences on how to present it (FR-20)."""


class CoreNotes(ContractModel):
    """Presenting notes of the core slides, the Cover and the Agenda.

    Attributes:
        decision_details: One entry per decision, in the order of the decisions.
    """

    cover: NoteSentences
    agenda: NoteSentences
    executive_summary: NoteSentences
    decisions: NoteSentences
    decision_details: tuple[NoteSentences, ...] = ()
    milestones: NoteSentences
    risks: NoteSentences
    change_requests: NoteSentences


class RestNotes(ContractModel):
    """Presenting notes of the Budget, Actions and Appendix slides."""

    budget: NoteSentences
    actions: NoteSentences
    appendix: NoteSentences


class PackCoreOutput(ContractModel):
    """The first call's output: the core slides and their notes, a complete draft alone."""

    executive_summary: ExecutiveSummary
    decisions_title: Text
    decisions: tuple[Decision, ...] = ()
    milestones: MilestoneSection
    risks: RiskSection
    change_requests_title: Text
    change_requests: tuple[ChangeRequestRow, ...] = ()
    notes: CoreNotes

    @model_validator(mode="after")
    def _one_detail_note_per_decision(self) -> Self:
        """Every decision detail slide has its notes, and no notes are left over."""
        if len(self.notes.decision_details) != len(self.decisions):
            msg = (
                f"one detail note per decision: {len(self.decisions)} decisions,"
                f" {len(self.notes.decision_details)} detail notes"
            )
            raise ValueError(msg)
        return self


class PackRestOutput(ContractModel):
    """The second call's output: Budget, Actions and Appendix, and their notes."""

    budget: BudgetSection
    actions_title: Text
    next_period: tuple[PackClaim, ...] = ()
    appendix: ClaimSlide
    notes: RestNotes
