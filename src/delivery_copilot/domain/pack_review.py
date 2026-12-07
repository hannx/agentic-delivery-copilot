"""What a SteerCo Pack version is shown and checked with: effective state, records, context.

A version holds text with fact tokens and IDs; :class:`PackReviewInputs` holds everything else,
rebuilt from the Program's state and the run's week. :func:`review_deck` is the version's deck
for the DM's review, with ``[Unverified]`` on every Claim that fails a text check, and
:func:`cover_text` its cover message as plain text.
"""

from __future__ import annotations

from dataclasses import dataclass

from delivery_contracts.facts import FactRegistry
from delivery_copilot.domain.claim_checks import ClaimRecords
from delivery_copilot.domain.cover_message import (
    PLACEHOLDER_BULLETS,
    cover_message_text,
    subject_statuses,
)
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_checks import TextFailure
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_text_checks import (
    UnknownId,
    check_pack_text,
    unknown_ids,
    unverified_pack_claims,
)
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.runs import PackContext, RunRecord
from delivery_copilot.domain.steerco_deck import DeckContext, build_deck
from delivery_copilot.domain.steerco_deck_view import SteercoDeck


def deck_context(record: RunRecord, context: PackContext) -> DeckContext:
    """Return the deck context of ``record``'s pack."""
    return DeckContext(
        program_id=record.program_id,
        program_name=context.program_name,
        run_id=record.run_id,
        as_of=context.as_of,
        meeting_date=context.meeting_date,
        reporting_week=record.week,
    )


@dataclass(frozen=True)
class PackReviewInputs:
    """Everything a version is shown and checked with, besides its own text.

    Attributes:
        state: The run's effective state after the DM's Overrides.
        records: The run's records, IDs and Fact Registry.
        context: The Program's name, the run and the dates.
    """

    state: EffectiveState
    records: ClaimRecords
    context: DeckContext

    @property
    def registry(self) -> FactRegistry:
        """The run's Fact Registry."""
        return self.records.registry

    def slides(self, version: PackVersion) -> PackSlides:
        """The slides ``version`` has."""
        return PackSlides.of(version.pack, self.state, self.context)

    def unknown_ids(self, version: PackVersion) -> tuple[UnknownId, ...]:
        """The IDs of ``version`` that name nothing of the run, with the valid ones."""
        return unknown_ids(version.pack, self.state, self.records)

    def text_failures(self, version: PackVersion) -> tuple[TextFailure, ...]:
        """Every failed text check of ``version``, its notes and its cover message."""
        bullets = version.cover_message or PLACEHOLDER_BULLETS
        return check_pack_text(version.pack, version.slide_notes, bullets, self.state, self.records)


def review_deck(version: PackVersion, inputs: PackReviewInputs) -> SteercoDeck:
    """Return the review deck of ``version``: Citations, review notes, ``[Unverified]`` marks."""
    claims = unverified_pack_claims(version.pack, inputs.text_failures(version))
    return build_deck(
        version.pack, inputs.registry, inputs.state, claims, inputs.context, version.slide_notes
    )


def cover_text(version: PackVersion, inputs: PackReviewInputs) -> str:
    """Return the cover message of ``version`` as plain text, rebuilt from its bullets."""
    return cover_message_text(
        version.cover_message or PLACEHOLDER_BULLETS,
        subject_statuses(version.pack.executive_summary, inputs.state),
        program_name=inputs.context.program_name,
        meeting_date=inputs.context.meeting_date,
        registry=inputs.registry,
    )
