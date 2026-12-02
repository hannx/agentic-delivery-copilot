"""The structured SteerCo Pack: what the Pack writer (Story 5.3) returns, before rendering.

Every quantity in the pack's text is a fact token ``[[fact:<fact ID>]]``; code puts the
fact's value in its place (G-8). A Claim carries its Citations (FR-20). No field holds a RAG
Status, a Risk Score or a CR Candidate's status: the pack names the subject by its stable ID
(Workstream or Milestone ID, Risk ID, CR Candidate ID) and code looks up the effective
value after the DM's Overrides. Slide order, drop and move rules are applied by code from
this model (FR-18), never written in it.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from typing import Annotated

from pydantic import Field

from delivery_contracts.analyst_output import Citations
from delivery_contracts.base import ContractModel, SourceId, Text, UniqueIds


class PackClaim(ContractModel):
    """One thing the pack says, with fact tokens for its numbers, and its Citations."""

    text: Text
    citations: Citations = ()


class ClaimSlide(ContractModel):
    """A slide of Claims under an action title (Benefits and KPIs, Appendix)."""

    title: Text
    claims: tuple[PackClaim, ...] = ()


class ExecutiveSummary(ClaimSlide):
    """The executive summary: its Claims and the RAG subjects whose status it shows.

    Attributes:
        rag_subject_ids: Workstream or Milestone IDs; code looks up each effective status.
    """

    rag_subject_ids: UniqueIds = ()


class DecisionOption(ContractModel):
    """One option of a decision the SteerCo is asked to take: its cost, timeline and risk."""

    name: Text
    cost: PackClaim
    timeline: PackClaim
    risk: PackClaim


class Decision(ContractModel):
    """A decision sought, shown in the summary table and on its own detail slide (FR-19).

    Attributes:
        title: The action title of its detail slide.
        question: The decision sought.
        options: The options, two or three.
        recommendation: The DM's draft recommendation.
        deadline: When the SteerCo must decide, as written, e.g. ``12 Dec 2026``.
        cost_of_delay: What deciding late costs.
        approval: The approval sentence the SteerCo is asked to agree.
        owner: Who decides; None shows the ``[Owner]`` placeholder.
    """

    title: Text
    question: PackClaim
    options: Annotated[tuple[DecisionOption, ...], Field(min_length=2, max_length=3)]
    recommendation: PackClaim
    deadline: Text
    cost_of_delay: PackClaim
    approval: Text
    owner: Text | None = None


class MilestoneRow(ContractModel):
    """A Milestone against its baseline; its RAG Status is looked up by its ID."""

    milestone_id: SourceId
    name: Text
    variance: PackClaim


class BudgetRow(ContractModel):
    """One line of the budget and forecast table."""

    line: Text
    figure: PackClaim


class RiskRow(ContractModel):
    """A top Risk or Issue with its owner and ask; its Risk Score is looked up by its Risk ID."""

    risk_id: SourceId
    description: PackClaim
    mitigation: PackClaim | None = None
    owner: Text | None = None
    """Who owns the Risk; None shows the ``[Owner]`` placeholder."""
    ask: PackClaim | None = None
    """What the SteerCo is asked to do; None shows "For awareness"."""


class ChangeRequestKind(StrEnum):
    """Whether a change request row is an approved Change Request or a CR Candidate."""

    APPROVED = "approved"
    CANDIDATE = "candidate"


class ChangeRequestRow(ContractModel):
    """An approved Change Request or a CR Candidate (looked up by its CR Candidate ID)."""

    change_request_id: SourceId
    kind: ChangeRequestKind
    description: PackClaim


class PreviousAction(ContractModel):
    """An action from the previous SteerCo; code decides whether it is overdue."""

    description: Text
    owner: Text | None = None
    due_date: date
    done: bool = False


class MilestoneSection(ContractModel):
    """Milestones vs baseline: the table and its "so what"."""

    title: Text
    rows: tuple[MilestoneRow, ...] = ()
    so_what: tuple[PackClaim, ...] = ()


class BudgetSection(ContractModel):
    """Budget and forecast: the table and its "so what"."""

    title: Text
    rows: tuple[BudgetRow, ...] = ()
    so_what: tuple[PackClaim, ...] = ()


class RiskSection(ContractModel):
    """Top risks and issues: the table and its "so what"."""

    title: Text
    rows: tuple[RiskRow, ...] = ()
    so_what: tuple[PackClaim, ...] = ()


class SteercoPack(ContractModel):
    """The regular SteerCo Pack's content, one field per FR-18 section."""

    executive_summary: ExecutiveSummary
    decisions_title: Text
    decisions: tuple[Decision, ...] = ()
    milestones: MilestoneSection
    budget: BudgetSection
    risks: RiskSection
    change_requests_title: Text
    change_requests: tuple[ChangeRequestRow, ...] = ()
    benefits: ClaimSlide
    actions_title: Text
    previous_actions: tuple[PreviousAction, ...] = ()
    next_period: tuple[PackClaim, ...] = ()
    appendix: ClaimSlide
