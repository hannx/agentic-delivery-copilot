"""Rebuild what a recorded run's SteerCo Pack is shown and checked with (Story 5.7).

:func:`load_pack_review` takes the run's facts, Signals, Review Items and Overrides from the
Program's state and reloads its week from its recorded source, refusing a week that changed
since. Conversational edits and finalisation both use it, so they check and render the same
pack the same way.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Protocol

from delivery_contracts.facts import Fact
from delivery_copilot.application.overrides import run_review
from delivery_copilot.application.report_miss import SourceFactory
from delivery_copilot.domain.claim_checks import ClaimRecords
from delivery_copilot.domain.followup import check_source_unchanged, followup_registry
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.overrides import effective_state
from delivery_copilot.domain.pack_review import (
    PackReviewInputs,
    cover_text,
    deck_context,
    review_deck,
)
from delivery_copilot.domain.pack_versions import PackVersion, RenderedPack
from delivery_copilot.ports.artifact import PackArtifactPort
from delivery_copilot.ports.state import StatePort


class PackReviewStatePort(StatePort, Protocol):
    """Reads a recorded run, its Review Items and Overrides, and its Follow-up facts."""

    def followup_facts(self, program_id: str, run_id: str) -> tuple[Fact, ...]:
        """Return every fact the Follow-ups of run ``run_id`` added, in the order added."""
        ...


@dataclass(frozen=True)
class PackReview:
    """A run's pack under review: what it is checked with, and how a version is rendered."""

    inputs: PackReviewInputs
    artifact: PackArtifactPort

    def render(self, version: PackVersion) -> RenderedPack:
        """Return the review .pptx and the cover message text of ``version``."""
        return RenderedPack(
            self.artifact.render_steerco_pack(review_deck(version, self.inputs)),
            cover_text(version, self.inputs),
        )


ReviewLoader = Callable[[StoredRun], Awaitable[PackReview | None]]
"""Loads a run's pack review; None for a run that recorded no pack context."""


async def load_pack_review(
    stored: StoredRun,
    *,
    state: PackReviewStatePort,
    source_factory: SourceFactory,
    artifact: PackArtifactPort,
) -> PackReview | None:
    """Return the pack review of ``stored``; None, reading nothing, without a pack context.

    Raises:
        SourceUnavailableError: If the source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        StateError: If the state cannot be read.
    """
    record = stored.record
    if record.pack_context is None:
        return None
    snapshot = await source_factory(record.source).load_week(record.program_id, record.week)
    check_source_unchanged(record, snapshot)
    registry = followup_registry(
        stored.facts, state.followup_facts(record.program_id, record.run_id)
    )
    signals = tuple(tracked.signal for tracked in stored.signals)
    review = run_review(
        state,
        program_id=record.program_id,
        run_id=record.run_id,
        previous_run_id=stored.previous_run_id,
        items=state.review_items(record.program_id, record.run_id),
    )
    inputs = PackReviewInputs(
        state=effective_state(review),
        records=ClaimRecords.from_snapshot(snapshot, signals, registry),
        context=deck_context(record, record.pack_context),
    )
    return PackReview(inputs, artifact)
