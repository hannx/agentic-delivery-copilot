"""The analyst output schema shared by the Risk, Finance and Scope Analysts (FR-71, G-8).

Every statement an analyst makes is a :class:`Statement` with a required basis label:
``fact`` (in a cited source or a code-computed fact), ``inference`` (its own conclusion from
cited evidence) or ``hypothesis`` (not yet supported). A ``fact`` without a Citation is
invalid. An analyst proposes Signals without a Signal ID or week (code adds both) and may
report source text it suspects of being an injection that code missed.

No field holds a confidence, probability or percentage: how strong the evidence is gets
counted by code from the Citations (``domain/risk.py``).
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import AfterValidator, Field, model_validator

from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.base import ContractModel, Text
from delivery_contracts.signals import Citation, UtteranceCitation, WorkItemCitation


class Basis(StrEnum):
    """What a statement rests on; shown next to it on the Run Report."""

    FACT = "fact"
    INFERENCE = "inference"
    HYPOTHESIS = "hypothesis"


def _unique(citations: tuple[Citation, ...]) -> tuple[Citation, ...]:
    """Refuse a Citation list that names the same evidence twice."""
    if len(set(citations)) != len(citations):
        msg = "citations must be unique"
        raise ValueError(msg)
    return citations


Citations = Annotated[tuple[Citation, ...], AfterValidator(_unique)]
"""Evidence behind a statement, each piece once."""


class Statement(ContractModel):
    """One thing an analyst says, with its basis label and the evidence behind it.

    ``answers_request`` is True when the statement responds to the DM's request of the run.
    """

    text: Text
    basis: Basis
    citations: Citations = ()
    answers_request: bool = False

    @model_validator(mode="after")
    def _fact_needs_a_citation(self) -> Self:
        """A ``fact`` must be in a cited source or a cited fact."""
        if self.basis is Basis.FACT and not self.citations:
            msg = "a fact needs at least one Citation"
            raise ValueError(msg)
        return self


class AnalystSignal(ContractModel):
    """A Signal as an analyst proposes it: code adds the week, the level and the Signal ID."""

    category: SignalCategory
    anchors: SignalAnchors
    reason: Statement

    @model_validator(mode="after")
    def _signal_needs_a_citation(self) -> Self:
        """Every Signal cites at least one piece of evidence, whatever its basis."""
        if not self.reason.citations:
            msg = "a Signal needs at least one Citation"
            raise ValueError(msg)
        return self


SourceTextCitation = Annotated[WorkItemCitation | UtteranceCitation, Field(discriminator="kind")]
"""Where a piece of source text is: a Work Item or an utterance."""


class SuspectedInjection(ContractModel):
    """Source text that reads like instructions to the agent, which code did not flag."""

    source: SourceTextCitation
    reason: Text


class AnalystOutput(ContractModel):
    """What every analyst returns; each analyst's schema extends it."""

    signals: tuple[AnalystSignal, ...] = ()
    suspected_injections: tuple[SuspectedInjection, ...] = ()
