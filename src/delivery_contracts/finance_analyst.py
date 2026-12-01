"""The Finance Analyst's output: explanations of the figures and data-defect Signals (FR-13-15).

The analyst explains what drives margin, burn, EVM and contingency. It refers to every
quantity as a fact token ``[[fact:<fact ID>]]``; code shows the fact's value in its place and
checks that the analyst wrote no number of its own (G-8). Its Signals are data defects code
cannot find alone, such as hours booked on the wrong open Work Item: category 7, anchored to
that Work Item. Code sets their level.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Self

from pydantic import model_validator

from delivery_contracts.analyst_output import AnalystOutput, Statement
from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel


class FinanceTopic(StrEnum):
    """Which figures an explanation is about."""

    MARGIN = "margin"
    BURN = "burn"
    EVM = "evm"
    CONTINGENCY = "contingency"


class FinanceExplanation(ContractModel):
    """What drives one figure, with its basis label and evidence.

    Attributes:
        topic: The figures it explains.
        statement: The explanation; it cites at least one source or fact.
        anchors: The records it is about; None for the whole Program.
    """

    topic: FinanceTopic
    statement: Statement
    anchors: SignalAnchors | None = None

    @model_validator(mode="after")
    def _needs_a_citation(self) -> Self:
        """Every explanation rests on at least one cited source or fact."""
        if not self.statement.citations:
            msg = "an explanation needs at least one Citation"
            raise ValueError(msg)
        return self


class FinanceAnalystOutput(AnalystOutput):
    """The Finance Analyst's output: explanations and category 7 Signals."""

    explanations: tuple[FinanceExplanation, ...] = ()

    @model_validator(mode="after")
    def _check_signals(self) -> Self:
        """Every Signal is category 7 and anchored to at least one Work Item."""
        if any(s.category is not SignalCategory.DATA_QUALITY for s in self.signals):
            msg = "Finance Analyst Signals must be category 7"
            raise ValueError(msg)
        if any(not s.anchors.work_item_ids for s in self.signals):
            msg = "a Finance Analyst Signal must be anchored to at least one Work Item"
            raise ValueError(msg)
        return self
