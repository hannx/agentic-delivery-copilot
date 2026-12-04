"""Record the DM's justification of a pack number that differs from its source (FR-27, AD-13).

One handler takes the typed :class:`JustifyNumberCommand`, whatever channel built it. It
refuses an unknown or final run, a run without a pack and anything that is not a current
mismatch of the pack's latest version. It makes no model call and reads no source. Like an
Override, the justification is recorded append-only and shown in the Overrides section of the
review Run Report, prepared first so a refusal records nothing.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Protocol

from delivery_copilot.application.overrides import review_page, run_in_review, run_review
from delivery_copilot.application.pack_review import PackReviewStatePort
from delivery_copilot.domain.errors import NoPackDraftError
from delivery_copilot.domain.followup import followup_registry
from delivery_copilot.domain.number_justifications import (
    JustifyNumberCommand,
    NumberJustification,
    find_mismatch,
    make_justification,
    version_mismatches,
)
from delivery_copilot.domain.overrides import RunReview, effective_state
from delivery_copilot.domain.pack_review import deck_context
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.report_section_overrides import check_marked_region
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.artifact import ArtifactPort
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.run_store import PackVersionStorePort, RunStorePort
from delivery_copilot.ports.state import PackEditLogPort

logger = logging.getLogger(__name__)


class JustificationStatePort(PackReviewStatePort, PackEditLogPort, Protocol):
    """Reads the run and its pack's edit log; appends the justification."""


class JustificationStorePort(RunStorePort, PackVersionStorePort, Protocol):
    """Reads the pack's latest version and the review Run Report, and writes the page."""


@dataclass(frozen=True)
class RecordedJustification:
    """A justification recorded on a run in review, and the updated Run Report page."""

    justification: NumberJustification
    report_path: Path


def _slides(record: RunRecord, version: PackVersion, review: RunReview) -> PackSlides | None:
    if record.pack_context is None:
        return None
    context = deck_context(record, record.pack_context)
    return PackSlides.of(version.pack, effective_state(review), context)


def handle_number_justification(  # noqa: PLR0913  # the command and one keyword per port
    command: JustifyNumberCommand,
    *,
    program_id: str,
    state: JustificationStatePort,
    run_store: JustificationStorePort,
    renderer: ArtifactPort,
    clock: Clock,
) -> RecordedJustification:
    """Record ``command`` on its run in review and update the review Run Report.

    Raises:
        UnknownRunError: If the Program's state has no such run.
        RunAlreadyFinalError: If the run is already final.
        NoPackDraftError: If the run has no SteerCo Pack draft in review.
        UnjustifiableNumberError: If the number is not a current mismatch, or is internal.
        RunNotInReviewError: If the run has no Run Report page in review.
        RunReportRegenerationError: If the page has no Overrides section to update.
        StateError: If the state cannot be read or the justification cannot be recorded.
    """
    stored = run_in_review(state, program_id, command.run_id)
    record = stored.record
    page = run_store.read_run_report(record)
    check_marked_region(page)
    latest = state.pack_edit_log(program_id, record.run_id).latest_version
    if latest is None:
        msg = f"run {record.run_id} has no SteerCo Pack draft in review; nothing was recorded"
        raise NoPackDraftError(msg)
    version = run_store.read_pack_version(record, latest)
    registry = followup_registry(stored.facts, state.followup_facts(program_id, record.run_id))
    review = run_review(
        state,
        program_id=program_id,
        run_id=record.run_id,
        previous_run_id=stored.previous_run_id,
        items=state.review_items(program_id, record.run_id),
    )
    mismatches = version_mismatches(version, registry, _slides(record, version, review))
    mismatch = find_mismatch(command, mismatches, registry)
    justification = make_justification(command, mismatch, program_id, clock.now())
    review = replace(review, justifications=(*review.justifications, justification))
    updated = review_page(page, record, review, renderer)
    state.record_number_justification(justification)
    report_path = run_store.write_run_report(record, updated)
    logger.info(  # location only: never the number or the DM's reason
        "Number justified on run %s at %s",
        record.run_id,
        justification.location,
        extra={"run_id": record.run_id, "program_id": program_id},
    )
    return RecordedJustification(justification, report_path)
