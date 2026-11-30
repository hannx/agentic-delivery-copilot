"""Answer-key schema: what the copilot should find each week, used only by the eval (FR-7)."""

from __future__ import annotations

from enum import IntEnum, StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from delivery_contracts.base import (
    ContractModel,
    ExactDecimal,
    Hours,
    Money,
    NonNegativeMoney,
    SourceId,
    Text,
    UniqueIds,
    Week,
)

MIN_DUPLICATES = 2
"""A Duplicate defect involves at least this many Work Items."""


class SignalCategory(IntEnum):
    """The seven rows of the routing matrix (PRD §8)."""

    TECHNICAL_TELEMETRY = 1
    LOCAL_BURN = 2
    SYSTEMIC_OVERSPEND = 3
    HIDDEN_SCOPE_CREEP = 4
    RISK_AND_STATUS = 5
    CLIENT_ESCALATION = 6
    DATA_QUALITY = 7


class RiskLevel(StrEnum):
    """Risk Score bands (FR-12); also used as the level of an expected Signal."""

    LOW = "Low"
    MEDIUM = "Medium"
    ELEVATED = "Elevated"
    HIGH = "High"
    CRITICAL = "Critical"


class RagStatus(StrEnum):
    """RAG Status of a Workstream or Milestone."""

    RED = "Red"
    AMBER = "Amber"
    GREEN = "Green"


class CRSourceType(StrEnum):
    """Which source type finds a CR Candidate (FR-15)."""

    TRANSCRIPT_PHRASE = "Transcript phrase"
    CONTRADICTION = "Contradiction"
    REOPENED_WORK_ITEM = "Reopened Work Item"


class DataDefectType(StrEnum):
    """Seeded data defects of FR-2, plus the unlinked contingency drawdown of FR-15."""

    DUPLICATE = "Duplicate"
    MISSING_ESTIMATE = "Missing Estimate"
    DUE_DATE_PAST_AT_CREATION = "Due date past at creation"
    HOURS_AFTER_CLOSE = "Hours after close"
    HOURS_ON_WRONG_WORK_ITEM = "Hours on wrong Work Item"
    UNLINKED_CONTINGENCY_DRAWDOWN = "Unlinked contingency drawdown"


class RagSubjectType(StrEnum):
    """What a RAG Status is about."""

    WORKSTREAM = "Workstream"
    MILESTONE = "Milestone"


class SignalAnchors(ContractModel):
    """The source records a finding (expected or produced) is anchored to (AD-6); at least one."""

    work_item_ids: UniqueIds = ()
    workstream_ids: UniqueIds = ()
    milestone_ids: UniqueIds = ()
    assumption_ids: UniqueIds = ()
    dependency_ids: UniqueIds = ()
    utterance_ids: UniqueIds = ()
    drawdown_ids: UniqueIds = ()
    """Contingency drawdowns: the only record an unlinked-drawdown Signal can be about (FR-15)."""

    @model_validator(mode="after")
    def _check_at_least_one_anchor(self) -> Self:
        """An expected finding is anchored to at least one source record of any type."""
        if not any(
            (
                self.work_item_ids,
                self.workstream_ids,
                self.milestone_ids,
                self.assumption_ids,
                self.dependency_ids,
                self.utterance_ids,
                self.drawdown_ids,
            )
        ):
            msg = "at least one anchor (of any anchor type) is required"
            raise ValueError(msg)
        return self


class ExpectedSignal(ContractModel):
    """A Signal the copilot should raise."""

    storyline_id: SourceId | None = None
    category: SignalCategory
    anchors: SignalAnchors
    level: RiskLevel
    detection_week: Week
    description: Text


class ExpectedRisk(ContractModel):
    """A Risk the copilot should log."""

    storyline_id: SourceId | None = None
    description: Text
    level: RiskLevel
    anchors: SignalAnchors
    detection_week: Week


class ExpectedIssue(ContractModel):
    """An Issue the copilot should log."""

    storyline_id: SourceId | None = None
    description: Text
    anchors: SignalAnchors
    detection_week: Week


class ExpectedCRCandidate(ContractModel):
    """A CR Candidate the copilot should propose."""

    storyline_id: SourceId | None = None
    description: Text
    source_type: CRSourceType
    anchors: SignalAnchors
    detection_week: Week

    @model_validator(mode="after")
    def _check_anchors_match_source_type(self) -> Self:
        """The anchors show the evidence its source type needs (FR-16).

        A Transcript phrase cites an utterance, a Reopened Work Item cites a Work Item, and a
        Contradiction (a Work Item against what was said in a meeting) cites both.
        """
        needs_utterance = self.source_type in {
            CRSourceType.TRANSCRIPT_PHRASE,
            CRSourceType.CONTRADICTION,
        }
        needs_work_item = self.source_type in {
            CRSourceType.REOPENED_WORK_ITEM,
            CRSourceType.CONTRADICTION,
        }
        if needs_utterance and not self.anchors.utterance_ids:
            msg = f"a {self.source_type.value} CR Candidate needs at least one utterance ID"
            raise ValueError(msg)
        if needs_work_item and not self.anchors.work_item_ids:
            msg = f"a {self.source_type.value} CR Candidate needs at least one Work Item ID"
            raise ValueError(msg)
        return self


class ExpectedDataDefect(ContractModel):
    """A seeded data defect the code checks should flag."""

    defect_type: DataDefectType
    work_item_ids: UniqueIds = ()
    drawdown_ids: UniqueIds = ()
    detection_week: Week

    @model_validator(mode="after")
    def _check_ids_match_defect_type(self) -> Self:
        """An unlinked drawdown names drawdowns only; every other defect names Work Items only.

        A Duplicate names at least two Work Items, the records that duplicate each other.
        """
        if self.defect_type is DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN:
            if not self.drawdown_ids:
                msg = "an unlinked drawdown defect needs at least one drawdown ID"
                raise ValueError(msg)
            if self.work_item_ids:
                msg = "an unlinked drawdown defect takes no Work Item IDs"
                raise ValueError(msg)
            return self
        if not self.work_item_ids:
            msg = "this defect type needs at least one Work Item ID"
            raise ValueError(msg)
        if self.drawdown_ids:
            msg = "this defect type takes no drawdown IDs"
            raise ValueError(msg)
        if (
            self.defect_type is DataDefectType.DUPLICATE
            and len(self.work_item_ids) < MIN_DUPLICATES
        ):
            msg = "a Duplicate defect needs at least two Work Item IDs"
            raise ValueError(msg)
        return self


class ExpectedRagStatus(ContractModel):
    """The RAG Status the copilot should propose for a Workstream or Milestone."""

    subject_type: RagSubjectType
    subject_id: SourceId
    status: RagStatus
    storyline_id: SourceId | None = None


class Storyline(ContractModel):
    """A seeded storyline that runs across weeks."""

    storyline_id: SourceId
    name: Text
    start_week: Week
    detection_week: Week

    @model_validator(mode="after")
    def _check_detection_after_start(self) -> Self:
        """A storyline cannot be detected before it starts."""
        if self.detection_week < self.start_week:
            msg = "detection week must not be before the start week"
            raise ValueError(msg)
        return self


class ExpectedEvmFigures(ContractModel):
    """Expected Earned Value figures of one scope (the Program or a Workstream) in a week.

    Money is rounded to 0.01 and ratios and weeks to 0.0001. A figure that is undefined
    (for example CPI before any Earned Value) is ``None``.
    """

    scope_id: SourceId
    planned_value: NonNegativeMoney
    earned_value: NonNegativeMoney
    actual_cost: NonNegativeMoney
    budget_at_completion: NonNegativeMoney
    burn_hours: Hours
    cost_variance: Money
    schedule_variance: Money
    cpi: ExactDecimal | None
    spi: ExactDecimal | None
    eac: Money | None
    etc: Money | None
    vac: Money | None
    tcpi: ExactDecimal | None
    earned_schedule: Annotated[ExactDecimal, Field(ge=0)]
    schedule_variance_time: ExactDecimal
    spi_time: Annotated[ExactDecimal, Field(ge=0)]


class ExpectedFinanceFigures(ContractModel):
    """Expected Program finance figures of one week: margin, contingency, Milestone terms, EVM."""

    week: Week
    planned_margin: Money
    forecast_margin: Money | None
    margin_vs_plan: Money | None
    contingency_used: NonNegativeMoney
    contingency_remaining: Money
    penalty_exposure: NonNegativeMoney
    bonus_at_risk: NonNegativeMoney
    evm: Annotated[tuple[ExpectedEvmFigures, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _check_unique_scopes(self) -> Self:
        """Each scope has one set of EVM figures."""
        scopes = [figures.scope_id for figures in self.evm]
        if len(set(scopes)) != len(scopes):
            msg = "EVM figures must name each scope_id once"
            raise ValueError(msg)
        return self


type DetectedItem = (
    ExpectedSignal | ExpectedRisk | ExpectedIssue | ExpectedCRCandidate | ExpectedDataDefect
)
"""An answer-key item that carries a detection week."""


class WeeklyAnswerKey(ContractModel):
    """Everything the copilot should find in one week."""

    week: Week
    signals: tuple[ExpectedSignal, ...] = ()
    risks: tuple[ExpectedRisk, ...] = ()
    issues: tuple[ExpectedIssue, ...] = ()
    cr_candidates: tuple[ExpectedCRCandidate, ...] = ()
    data_defects: tuple[ExpectedDataDefect, ...] = ()
    rag_statuses: tuple[ExpectedRagStatus, ...] = ()
    finance: ExpectedFinanceFigures | None = None

    def detected_items(self) -> tuple[tuple[str, DetectedItem], ...]:
        """All items of this week that carry a detection week, each with its position."""
        lists: tuple[tuple[str, tuple[DetectedItem, ...]], ...] = (
            ("signals", self.signals),
            ("risks", self.risks),
            ("issues", self.issues),
            ("cr_candidates", self.cr_candidates),
            ("data_defects", self.data_defects),
        )
        return tuple(
            (f"{name}[{index}]", item) for name, items in lists for index, item in enumerate(items)
        )

    @model_validator(mode="after")
    def _check_weeks_and_rag_subjects(self) -> Self:
        """No item is detected after this week; one RAG Status per subject; finance of this week."""
        for position, item in self.detected_items():
            if item.detection_week > self.week:
                msg = f"{position}: detection week must not be later than its answer-key week"
                raise ValueError(msg)
        subjects = [(rag.subject_type, rag.subject_id) for rag in self.rag_statuses]
        if len(set(subjects)) != len(subjects):
            msg = "one RAG Status per subject type and subject ID per week"
            raise ValueError(msg)
        if self.finance is not None and self.finance.week != self.week:
            msg = "finance figures must be for the answer-key week"
            raise ValueError(msg)
        return self


class FollowUpAnswer(ContractModel):
    """The expected answer to the Follow-up Run question: the Pareto SKU set (FR-10)."""

    question: Text
    pareto_sku_ids: Annotated[UniqueIds, Field(min_length=1)]


class AnswerKey(ContractModel):
    """The full answer key of one generated Program."""

    program_id: SourceId
    storylines: tuple[Storyline, ...]
    weeks: Annotated[tuple[WeeklyAnswerKey, ...], Field(min_length=1)]
    follow_up: FollowUpAnswer

    @model_validator(mode="after")
    def _check_unique_weeks_and_storylines(self) -> Self:
        """Each week and each storyline appears once."""
        weeks = [weekly.week for weekly in self.weeks]
        if len(set(weeks)) != len(weeks):
            msg = "answer-key weeks must be unique"
            raise ValueError(msg)
        storyline_ids = [storyline.storyline_id for storyline in self.storylines]
        if len(set(storyline_ids)) != len(storyline_ids):
            msg = "storyline IDs must be unique"
            raise ValueError(msg)
        return self

    @model_validator(mode="after")
    def _check_storyline_links(self) -> Self:
        """Every storyline link names a listed storyline, and nothing precedes its start."""
        start_weeks = {
            storyline.storyline_id: storyline.start_week for storyline in self.storylines
        }
        for week_index, weekly in enumerate(self.weeks):
            linked: list[tuple[str, str | None, int]] = [
                (position, item.storyline_id, item.detection_week)
                for position, item in weekly.detected_items()
                if not isinstance(item, ExpectedDataDefect)
            ]
            linked += [
                (f"rag_statuses[{index}]", rag.storyline_id, weekly.week)
                for index, rag in enumerate(weekly.rag_statuses)
            ]
            for position, storyline_id, week in linked:
                where = f"weeks[{week_index}].{position}"
                if storyline_id is None:
                    continue
                if storyline_id not in start_weeks:
                    msg = f"{where}: storyline_id must name a listed storyline"
                    raise ValueError(msg)
                if week < start_weeks[storyline_id]:
                    msg = f"{where}: detected before its storyline starts"
                    raise ValueError(msg)
        return self
