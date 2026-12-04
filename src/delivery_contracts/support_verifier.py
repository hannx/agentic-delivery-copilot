"""What the Citation support verifier answers, and how far it agrees with the author (FR-39).

The verifier (role ``support_verifier``, Story 3.10) reads Claims with the text they cite. Its
verdict on a Claim is one value that holds the verdict and the reason together, so the two
cannot contradict each other, and no free text of the model reaches a report, the Error Log or
another prompt. :class:`SupportAgreement` is the result of comparing its verdicts with the
author's own labels; it counts only for the verifier version it was measured with.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Annotated, Self

from pydantic import Field, model_validator

from delivery_contracts.base import ContractModel, SourceId


class SupportFinding(StrEnum):
    """Whether the cited text supports the Claim and, if not, why."""

    SUPPORTED = "supported"
    SAYS_LESS = "says_less"
    OTHER_SUBJECT = "other_subject"
    SAYS_OPPOSITE = "says_opposite"

    @property
    def supports(self) -> bool:
        """Whether the cited text supports the Claim."""
        return self is SupportFinding.SUPPORTED


class ClaimVerdict(ContractModel):
    """The verdict on one Claim of the call."""

    claim_id: SourceId
    finding: SupportFinding


class SupportVerdicts(ContractModel):
    """One verdict for each Claim of the call."""

    verdicts: tuple[ClaimVerdict, ...]


Count = Annotated[int, Field(strict=True, ge=0)]


class SupportAgreement(ContractModel):
    """How often one verifier version agreed with the author on the same Claims."""

    verifier_version: SourceId
    compared: Annotated[int, Field(strict=True, ge=1)]
    """Claims with both a label of the author and a verdict."""
    agreed: Count
    unsupported: Count
    """Claims the author found not supported."""
    caught: Count
    """Of those, the Claims the verifier also found not supported."""

    @model_validator(mode="after")
    def _counts_fit_together(self) -> Self:
        """Every missed unsupported Claim is a disagreement; every caught one an agreement."""
        if not self.caught <= self.unsupported <= self.compared:
            msg = "caught, unsupported and compared Claims do not fit together"
            raise ValueError(msg)
        if not self.caught <= self.agreed <= self.compared - (self.unsupported - self.caught):
            msg = "the agreed Claims do not fit the other counts"
            raise ValueError(msg)
        return self
