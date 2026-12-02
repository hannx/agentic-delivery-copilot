"""The Follow-up orchestrator's answer to the DM's question on a stored week (Story 6.2).

A :class:`FollowupAnswer` is an :class:`AnalystOutput`, so the verification gate of Story 3.9
checks its Claims unchanged. Every Claim is a :class:`Statement` that cites at least one piece
of evidence (a fact, a Work Item, an utterance or a Signal), whatever its basis label, and
writes every quantity as a ``[[fact:<id>]]`` token (G-8). An answer raises no Signals: a
Follow-up explains a week, it never changes the week's Signals.
"""

from __future__ import annotations

from typing import Annotated, Self

from pydantic import Field, model_validator

from delivery_contracts.analyst_output import AnalystOutput, AnalystSignal, Statement


class FollowupAnswer(AnalystOutput):
    """The orchestrator's answer: one or more cited Claims, no Signals."""

    signals: Annotated[tuple[AnalystSignal, ...], Field(max_length=0)] = ()
    claims: Annotated[tuple[Statement, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _every_claim_cites(self) -> Self:
        """Every Claim of the answer cites at least one piece of evidence."""
        if any(not claim.citations for claim in self.claims):
            msg = "every Claim of a Follow-up answer needs at least one Citation"
            raise ValueError(msg)
        return self
