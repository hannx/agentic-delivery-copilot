"""The Scope Analyst's output: CR Candidates and judgements on reopened Work Items (FR-16).

The analyst proposes CR Candidates of two source types, a Transcript phrase and a
Contradiction, each citing its evidence: a phrase cites at least one utterance; a
Contradiction cites an utterance and a Work Item. Reopened Work Items are found by code
(``domain/data_defects.py``); the analyst only judges each one as outside or within its
acceptance criteria and requirements, citing it. Code turns an "outside" judgement into a
Reopened Work Item CR Candidate, numbers every CR Candidate as a category 4 Signal and sets
its level. No field holds a number (G-8), and the DM decides what happens to each CR
Candidate.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal, Self

from pydantic import model_validator

from delivery_contracts.analyst_output import AnalystOutput, Statement
from delivery_contracts.answer_key import CRSourceType, SignalCategory
from delivery_contracts.base import ContractModel, SourceId
from delivery_contracts.signals import UtteranceCitation, WorkItemCitation

ProposedSourceType = Literal[CRSourceType.TRANSCRIPT_PHRASE, CRSourceType.CONTRADICTION]
"""The source types the analyst may propose; a Reopened Work Item comes only from code."""


class ScopeVerdict(StrEnum):
    """Whether the work asked for on a reopened Work Item is outside or within its scope."""

    OUTSIDE = "outside"
    WITHIN = "within"


class ReopenedJudgement(ContractModel):
    """The analyst's judgement on one reopened Work Item from its list, citing that Work Item."""

    work_item_id: SourceId
    verdict: ScopeVerdict
    reason: Statement

    @model_validator(mode="after")
    def _cites_its_work_item(self) -> Self:
        """The reason cites the Work Item being judged."""
        if WorkItemCitation(work_item_id=self.work_item_id) not in self.reason.citations:
            msg = f"a judgement must cite Work Item {self.work_item_id}"
            raise ValueError(msg)
        return self


class CRCandidateProposal(ContractModel):
    """A CR Candidate the analyst found in what was said: a Transcript phrase or a Contradiction.

    Its anchors are derived by code from the Citations of its description.
    """

    source_type: ProposedSourceType
    description: Statement

    @model_validator(mode="after")
    def _cites_the_evidence_of_its_source_type(self) -> Self:
        """Both source types cite an utterance; a Contradiction also cites a Work Item."""
        citations = self.description.citations
        label = self.source_type.value
        if not any(isinstance(c, UtteranceCitation) for c in citations):
            msg = f"a {label} CR Candidate needs at least one utterance Citation"
            raise ValueError(msg)
        needs_work_item = self.source_type is CRSourceType.CONTRADICTION
        if needs_work_item and not any(isinstance(c, WorkItemCitation) for c in citations):
            msg = f"a {label} CR Candidate needs at least one Work Item Citation"
            raise ValueError(msg)
        return self


class ScopeAnalystOutput(AnalystOutput):
    """The Scope Analyst's output: CR Candidates, reopened judgements and category 4 Signals."""

    cr_candidates: tuple[CRCandidateProposal, ...] = ()
    reopened_judgements: tuple[ReopenedJudgement, ...] = ()

    @model_validator(mode="after")
    def _check_signals_and_judgements(self) -> Self:
        """Every Signal is category 4; each reopened Work Item is judged once."""
        if any(s.category is not SignalCategory.HIDDEN_SCOPE_CREEP for s in self.signals):
            msg = "Scope Analyst Signals must be category 4"
            raise ValueError(msg)
        judged = [judgement.work_item_id for judgement in self.reopened_judgements]
        if len(set(judged)) != len(judged):
            msg = "one judgement per Work Item"
            raise ValueError(msg)
        return self
