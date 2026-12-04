"""The conversational editor's structured output: one edit of the SteerCo Pack (Story 5.6).

The DM asks for a change in plain language (``copilot edit``); the conversational editor
returns it as text replacements, each naming the client-text block it replaces by its
location in the pack (``decisions[0].title``, ``notes.risks[0]``), optionally with a Claim's
new Citations, and a short summary of the
edit. Code applies the replacements, checks the changed blocks and keeps the summary only if
it quotes no pack text (FR-23, FR-26).
"""

from __future__ import annotations

from typing import Annotated, Final, Self

from pydantic import Field, StringConstraints, model_validator

from delivery_contracts.analyst_output import Citations
from delivery_contracts.base import ContractModel, Text

MAX_CHANGES: Final = 12
"""The most text blocks one edit replaces."""
LOCATION_PATTERN: Final = r"^[a-z_]+(?:\[\d+\])*(?:\.[a-z_]+(?:\[\d+\])*)*$"
"""A client-text location: dotted field names, each with optional ``[index]`` parts."""

Location = Annotated[str, StringConstraints(pattern=LOCATION_PATTERN)]


class TextChange(ContractModel):
    """One replacement: the whole new text of the block at ``location``.

    Attributes:
        location: The block.
        new_text: Its whole new text; the current text when only the Citations change.
        citations: A Claim's new Citations; None keeps the ones it has.
    """

    location: Location
    new_text: Text
    citations: Citations | None = None


class PackEditOutput(ContractModel):
    """The editor's edit: a short summary and 1 to 12 replacements, one per location.

    Attributes:
        summary: What the edit changed, in a few words.
        changes: The replacements, each at a different location.
    """

    summary: Text
    changes: Annotated[tuple[TextChange, ...], Field(min_length=1, max_length=MAX_CHANGES)]

    @model_validator(mode="after")
    def _each_location_once(self) -> Self:
        """Refuse two replacements of one block: which one would win is unclear."""
        locations = [change.location for change in self.changes]
        if len(set(locations)) != len(locations):
            msg = "each location is changed at most once"
            raise ValueError(msg)
        return self
