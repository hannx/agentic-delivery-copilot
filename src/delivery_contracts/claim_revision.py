"""What an analyst returns when the verification gate sends Claims back (Story 3.9, AD-7).

A Claim is one Statement or one suspected-injection reason of an analyst's output, found at
its location (``raid_entries[0].description``). The gate sends the failing Claims back with
the checks they failed; the analyst returns each one it revises at its location, with its new
text and Citations. Code puts each revised Claim in place, keeps its basis label, and ignores
a location that did not fail or a revision that does not validate; a Claim left out stays as
it was. No field holds a number (G-8).
"""

from __future__ import annotations

from delivery_contracts.analyst_output import Citations
from delivery_contracts.base import ContractModel, Text


class RevisedClaim(ContractModel):
    """One revised Claim: where it is, its new text and the evidence behind it."""

    location: Text
    text: Text
    citations: Citations = ()


class ClaimRevisionOutput(ContractModel):
    """The analyst's revisions of the Claims sent back to it."""

    claims: tuple[RevisedClaim, ...] = ()
