"""The SteerCo Pack model and its slide order (FR-18, FR-19).

The model says what each slide holds; it is what the Pack writer fills (Story 5.3). Prose
refers to numbers only as fact tokens ``[[fact:<id>]]`` and to RAG Statuses only by subject
ID, so values always come from the Fact Registry and effective state, never from the text.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from enum import StrEnum
from typing import Annotated, Final, Self

from pydantic import Field, model_validator

from delivery_contracts.analyst_output import Citations
from delivery_contracts.base import ContractModel, SourceId, Text

MIN_OPTIONS: Final = 2
MAX_OPTIONS: Final = 3
"""A decision slide offers two or three options on the same rows (FR-19)."""


class PackVariant(StrEnum):
    """Which version of the pack is drawn: review shows Citations, final does not (FR-20)."""

    REVIEW = "review"
    FINAL = "final"


class SlideKind(StrEnum):
    """The slides of the regular SteerCo Pack, named as in FR-18."""

    COVER = "cover"
    AGENDA = "agenda"
    EXECUTIVE_SUMMARY = "executive_summary"
    DECISIONS = "decisions"
    DECISION_DETAIL = "decision_detail"
    MILESTONES = "milestones"
    BUDGET = "budget"
    RISKS = "risks"
    CHANGE_REQUESTS = "change_requests"
    BENEFITS = "benefits"
    ACTIONS = "actions"
    READ_BACK = "read_back"
    APPENDIX = "appendix"


class PackText(ContractModel):
    """Text on a slide, which may hold fact tokens, and the Citations of its Claim."""

    text: Text
    citations: Citations = ()


class AgendaSlide(ContractModel):
    """Agenda; the decisions sought are listed from the Decisions slide, never typed twice."""

    title: PackText
    items: tuple[PackText, ...]


class StatusCard(ContractModel):
    """One status on the Executive summary: a RAG subject, its label and one-line reason."""

    subject_id: SourceId
    label: Text
    reason: PackText


MAX_STATUS_CARDS: Final = 5
"""Status cards side by side on the Executive summary."""


class ExecutiveSummarySlide(ContractModel):
    """Status per subject (at most five) and at most three key messages."""

    title: PackText
    cards: Annotated[tuple[StatusCard, ...], Field(max_length=MAX_STATUS_CARDS)]
    messages: Annotated[tuple[PackText, ...], Field(max_length=3)] = ()


class DecisionOption(ContractModel):
    """One option of a decision, on the same rows as the others: cost, timeline, risk."""

    name: Text
    cost: PackText
    timeline: PackText
    risk: PackText
    recommended: bool = False


class Decision(ContractModel):
    """A decision the committee is asked to take, with its detail slide's content."""

    decision_id: SourceId
    question: PackText
    detail_title: PackText
    options: tuple[DecisionOption, ...]
    deadline: date
    cost_of_delay: PackText
    approval: PackText

    @model_validator(mode="after")
    def _check_options(self) -> Self:
        """Two or three options and exactly one marked Draft recommendation."""
        if not MIN_OPTIONS <= len(self.options) <= MAX_OPTIONS:
            msg = f"a decision needs {MIN_OPTIONS} to {MAX_OPTIONS} options"
            raise ValueError(msg)
        if sum(option.recommended for option in self.options) != 1:
            msg = "a decision marks exactly one option as the Draft recommendation"
            raise ValueError(msg)
        return self


class DecisionsSlide(ContractModel):
    """The decisions required; each gets its own detail slide."""

    title: PackText
    decisions: tuple[Decision, ...] = ()


class MilestoneRow(ContractModel):
    """A Milestone against its approved baseline; its RAG Status comes from effective state."""

    subject_id: SourceId
    name: Text
    baseline: date
    forecast: PackText
    comment: PackText


class MilestonesSlide(ContractModel):
    """Milestones vs baseline."""

    title: PackText
    rows: tuple[MilestoneRow, ...] = ()


class BudgetRow(ContractModel):
    """A client-safe budget line: approved and forecast amounts as fact tokens."""

    line: Text
    approved: PackText
    forecast: PackText
    comment: PackText


class BudgetSlide(ContractModel):
    """Budget and forecast."""

    title: PackText
    rows: tuple[BudgetRow, ...] = ()


class RiskRow(ContractModel):
    """A risk or issue with its owner and an ask or "For awareness"."""

    risk: PackText
    owner: Text
    rating: Text
    ask: PackText


class RisksSlide(ContractModel):
    """Top risks and issues."""

    title: PackText
    rows: tuple[RiskRow, ...] = ()


class ChangeRequestRow(ContractModel):
    """A Change Request or CR Candidate."""

    cr_id: SourceId
    description: PackText
    impact: PackText
    status: Text


class ChangeRequestsSlide(ContractModel):
    """Change requests; dropped from the pack when it has no rows."""

    title: PackText
    rows: tuple[ChangeRequestRow, ...] = ()


class KpiRow(ContractModel):
    """A benefit or KPI with target and current value."""

    kpi: Text
    target: PackText
    current: PackText
    comment: PackText


class BenefitsSlide(ContractModel):
    """Benefits and KPIs."""

    title: PackText
    rows: tuple[KpiRow, ...] = ()


class ActionRow(ContractModel):
    """An action from the previous meeting."""

    action: Text
    owner: Text
    due: date
    done: bool = False

    def overdue(self, as_of: date) -> bool:
        """Whether the action is still open after its due date."""
        return not self.done and self.due < as_of


class ActionsSlide(ContractModel):
    """Previous actions and next period."""

    title: PackText
    previous: tuple[ActionRow, ...] = ()
    next_period: tuple[PackText, ...] = ()


class AppendixSlide(ContractModel):
    """Appendix: definitions, sources, backup."""

    title: PackText
    items: tuple[PackText, ...] = ()


class SteerCoPack(ContractModel):
    """A regular SteerCo Pack: what each slide holds (the Read-back slide holds nothing)."""

    program_name: Text
    meeting: Text
    meeting_date: date
    as_of: date
    source: Text
    agenda: AgendaSlide
    executive_summary: ExecutiveSummarySlide
    decisions: DecisionsSlide
    milestones: MilestonesSlide
    budget: BudgetSlide
    risks: RisksSlide
    change_requests: ChangeRequestsSlide
    benefits: BenefitsSlide
    actions: ActionsSlide
    appendix: AppendixSlide


@dataclass(frozen=True)
class SlideRef:
    """A slide in the pack's order; ``decision`` indexes the decision of a detail slide."""

    kind: SlideKind
    decision: int | None = None


def pack_slide_order(pack: SteerCoPack) -> tuple[SlideRef, ...]:
    """Return the pack's slides in the FR-18 order.

    Change requests is dropped when it has no rows; Previous actions and next period moves
    right after the Agenda when a previous action is overdue at the as-of date.
    """
    overdue = any(action.overdue(pack.as_of) for action in pack.actions.previous)
    actions = SlideRef(SlideKind.ACTIONS)
    order = [SlideRef(SlideKind.COVER), SlideRef(SlideKind.AGENDA)]
    if overdue:
        order.append(actions)
    order += [SlideRef(SlideKind.EXECUTIVE_SUMMARY), SlideRef(SlideKind.DECISIONS)]
    order += [
        SlideRef(SlideKind.DECISION_DETAIL, index) for index in range(len(pack.decisions.decisions))
    ]
    order += [SlideRef(SlideKind.MILESTONES), SlideRef(SlideKind.BUDGET), SlideRef(SlideKind.RISKS)]
    if pack.change_requests.rows:
        order.append(SlideRef(SlideKind.CHANGE_REQUESTS))
    order.append(SlideRef(SlideKind.BENEFITS))
    if not overdue:
        order.append(actions)
    order += [SlideRef(SlideKind.READ_BACK), SlideRef(SlideKind.APPENDIX)]
    return tuple(order)
