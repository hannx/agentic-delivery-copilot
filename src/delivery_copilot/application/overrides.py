"""Record an Override and update the review Run Report (FR-25, AD-13, G-4).

One handler takes every typed Override command, whatever channel built it. It refuses an
unknown run, a final run and a target that is not one of the run's Review Items of that
kind (naming the valid IDs). A review page made before Overrides has no section to update,
so it is refused first and nothing is recorded. The handler then prepares the page: it
renders the Overrides section alone, with the new Override, and splices it into the review
page. Next the Override is recorded (append-only), and then the page is written. If that
write fails the Override is kept, and the page catches up on the next Override, since the
section is rebuilt from the state. Other sections keep the copilot's proposals.

:func:`run_review` gathers a run's Review Items, its own Overrides and those carried from
its previous final week, walking the chain of previous final runs through the state.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, replace
from pathlib import Path

from delivery_copilot.domain.errors import (
    RunAlreadyFinalError,
    UnknownOverrideTargetError,
    UnknownRunError,
)
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.override_commands import OverrideCommand
from delivery_copilot.domain.overrides import (
    Override,
    ReviewedRun,
    ReviewItem,
    RunReview,
    carry_overrides,
    make_override,
)
from delivery_copilot.domain.report_section_overrides import (
    check_marked_region,
    overrides_report,
    replace_marked_region,
)
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.artifact import ArtifactPort
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.run_store import RunStorePort
from delivery_copilot.ports.state import StatePort

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class RecordedOverride:
    """An Override recorded on a run in review, and the updated Run Report page."""

    override: Override
    report_path: Path


def _chain(state: StatePort, program_id: str, previous_run_id: str | None) -> list[ReviewedRun]:
    """The previous final runs, oldest first, following each run's previous final week."""
    chain: list[ReviewedRun] = []
    seen: set[str] = set()
    run_id = previous_run_id
    while run_id is not None and run_id not in seen:
        seen.add(run_id)
        stored = state.stored_run(program_id, run_id)
        if stored is None:
            logger.warning(
                "Previous final run %s is not recorded; Overrides before it are not carried",
                run_id,
                extra={"run_id": run_id},
            )
            return chain[::-1]
        chain.append(
            ReviewedRun(
                run_id=run_id,
                week=stored.record.week,
                items=state.review_items(program_id, run_id),
                overrides=state.overrides(program_id, run_id),
            )
        )
        run_id = stored.previous_run_id
    if run_id is not None and run_id in seen:
        logger.warning(
            "The chain of previous final runs returns to run %s; it is cut there",
            run_id,
            extra={"run_id": run_id},
        )
    return chain[::-1]


def run_review(
    state: StatePort,
    *,
    program_id: str,
    run_id: str,
    previous_run_id: str | None,
    items: tuple[ReviewItem, ...],
) -> RunReview:
    """Return the run's Review Items with its own, carried and lapsed Overrides."""
    carried, lapsed = carry_overrides(_chain(state, program_id, previous_run_id), items)
    return RunReview(
        items=items,
        overrides=state.overrides(program_id, run_id),
        carried=carried,
        lapsed=lapsed,
        justifications=state.number_justifications(program_id, run_id),
    )


def run_in_review(state: StatePort, program_id: str, run_id: str) -> StoredRun:
    """Return the recorded run ``run_id``, which the DM can still change.

    Raises:
        UnknownRunError: If the Program's state has no such run.
        RunAlreadyFinalError: If the run is already final.
    """
    stored = state.stored_run(program_id, run_id)
    if stored is None:
        msg = f"run {run_id} is not recorded for Program {program_id}"
        raise UnknownRunError(msg)
    if stored.status == "final":
        msg = f"run {run_id} is already final; Overrides are recorded on a run in review"
        raise RunAlreadyFinalError(msg)
    return stored


def _target(command: OverrideCommand, items: tuple[ReviewItem, ...]) -> ReviewItem:
    kind = command.override_kind
    for item in items:
        if item.key == (kind, command.target_id):
            return item
    valid = ", ".join(item.target_id for item in items if item.kind is kind) or "none"
    msg = f"{command.target_id} is not a {kind} Review Item of run {command.run_id}; valid: {valid}"
    raise UnknownOverrideTargetError(msg)


def review_page(page: str, record: RunRecord, review: RunReview, renderer: ArtifactPort) -> str:
    """Return the review ``page`` with its Overrides section rendered again from ``review``.

    Raises:
        RunReportRegenerationError: If the page has no Overrides section to update.
    """
    fresh = renderer.render_run_report(overrides_report(record, review))
    return replace_marked_region(page, fresh)


def handle_override(  # noqa: PLR0913  # the command and one keyword per port
    command: OverrideCommand,
    *,
    program_id: str,
    state: StatePort,
    run_store: RunStorePort,
    renderer: ArtifactPort,
    clock: Clock,
) -> RecordedOverride:
    """Record ``command`` on its run in review and update the review Run Report.

    Raises:
        UnknownRunError: If the Program's state has no such run.
        RunAlreadyFinalError: If the run is already final.
        UnknownOverrideTargetError: If the target is not one of the run's Review Items of
            that kind; the message names the valid IDs.
        RunNotInReviewError: If the run has no Run Report page in review.
        RunReportRegenerationError: If the page has no Overrides section to update.
        StateError: If the state cannot be read or the Override cannot be recorded.
    """
    stored = run_in_review(state, program_id, command.run_id)
    record = stored.record
    page = run_store.read_run_report(record)
    check_marked_region(page)  # a page made before Overrides: refused before the target
    items = state.review_items(program_id, record.run_id)
    override = make_override(
        command,
        _target(command, items),
        program_id=program_id,
        week=record.week,
        recorded_at=clock.now(),
    )
    review = run_review(
        state,
        program_id=program_id,
        run_id=record.run_id,
        previous_run_id=stored.previous_run_id,
        items=items,
    )
    review = replace(review, overrides=(*review.overrides, override))
    updated = review_page(
        page, record, review, renderer
    )  # before recording: a refusal records nothing
    state.record_override(override)
    report_path = run_store.write_run_report(record, updated)
    logger.info(
        "Override recorded on run %s: %s %s (%s)",
        record.run_id,
        override.kind.value,
        override.target_id,
        override.direction.value,
        extra={
            "run_id": record.run_id,
            "program_id": program_id,
            "override_kind": override.kind.value,
            "direction": override.direction.value,
        },
    )
    return RecordedOverride(override=override, report_path=report_path)
