"""Finalise a run: make its week final and its record immutable (FR-73, AD-14).

Finalising refuses an unknown run, a run already final, a run whose week already has a final
run, and a run whose comparison is stale (a week was finalised after the run was made, so
its Signal IDs and trends no longer follow from the previous final week). Then the run store
writes ``final/`` and removes ``review/``, and only then is the finalisation recorded: a
crash in between leaves files but no record, and a retry fails on the existing ``final/``.
A run with a SteerCo Pack is refused until the pack is ready
(:mod:`~delivery_copilot.application.final_pack`); its files go into ``final/`` and its open
previous actions are recorded for the next week's pack.
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final, Protocol

from delivery_copilot.application.final_pack import FinalPack
from delivery_copilot.domain.errors import (
    RunAlreadyFinalError,
    StaleComparisonError,
    UnknownRunError,
    WeekAlreadyFinalError,
)
from delivery_copilot.domain.history import StoredRun
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.run_store import RunStorePort
from delivery_copilot.ports.state import PackActionsStatePort, StatePort

logger = logging.getLogger(__name__)

AFTER_LAST_WEEK: Final = 1000
"""Above every Program week (a Signal ID holds at most week 999): asks for the latest final run."""


PackBuilder = Callable[[StoredRun], FinalPack | None]
"""Checks the run's pack and returns its final files; None for a run without a pack."""


class FinaliseStatePort(StatePort, PackActionsStatePort, Protocol):
    """Reads the run and its Program's final weeks; records the finalisation."""


@dataclass(frozen=True)
class FinalisedRun:
    """A run made final: its record, its ``final/`` folder and when it was finalised.

    ``pack_files`` names the SteerCo Pack's files in the folder; none without a pack.
    """

    record: RunRecord
    final_folder: Path
    finalised_at: datetime
    pack_files: tuple[str, ...] = ()


def _finalisable(state: StatePort, program_id: str, run_id: str) -> StoredRun:
    stored = state.stored_run(program_id, run_id)
    if stored is None:
        msg = f"run {run_id} is not recorded for Program {program_id}"
        raise UnknownRunError(msg)
    if stored.status == "final":
        msg = f"run {run_id} is already final"
        raise RunAlreadyFinalError(msg)
    week = stored.record.week
    existing = state.final_run_of_week(program_id, week)
    if existing is not None:
        msg = f"week {week} of Program {program_id} already has a final run: {existing}"
        raise WeekAlreadyFinalError(msg)
    latest = state.latest_final_before(program_id, week)
    if latest != stored.previous_run_id:
        compared = stored.previous_run_id or "no final week"
        msg = (
            f"run {run_id} was compared with {compared}, but the previous final week is now "
            f"run {latest}: start a new run of week {week}"
        )
        raise StaleComparisonError(msg)
    _check_no_later_final(state, program_id, stored)
    return stored


def _check_no_later_final(state: StatePort, program_id: str, stored: StoredRun) -> None:
    """Refuse to finalise a week once a later week is final: its continuity would break."""
    latest = state.latest_final_before(program_id, AFTER_LAST_WEEK)
    if latest is None:
        return
    later = state.stored_run(program_id, latest)
    if later is not None and later.record.week > stored.record.week:
        msg = (
            f"week {later.record.week} is already final (run {latest}), so week "
            f"{stored.record.week} can no longer be finalised: weeks must be finalised in order"
        )
        raise StaleComparisonError(msg)


def finalise_run(  # noqa: PLR0913  # the run and one keyword per port
    *,
    program_id: str,
    run_id: str,
    state: FinaliseStatePort,
    run_store: RunStorePort,
    clock: Clock,
    pack_builder: PackBuilder | None = None,
) -> FinalisedRun:
    """Finalise run ``run_id`` of the Program.

    Args:
        program_id: The Program.
        run_id: The run in review.
        state: The Program's state.
        run_store: Writes the ``final/`` folder.
        clock: Gives the finalisation time.
        pack_builder: Checks the run's SteerCo Pack; None finalises without its files.

    Raises:
        UnknownRunError: If the Program's state has no such run.
        RunAlreadyFinalError: If the run is already final.
        WeekAlreadyFinalError: If another run of its week is final; the message names it.
        StaleComparisonError: If its previous final week has changed since it was made, or a
            later week is already final.
        RunNotInReviewError: If the run has no Run Report page in review.
        RunFolderExistsError: If the run already has a ``final/`` folder.
        PackNotReadyError: If its pack fails a readiness check; nothing is written.
        SourceChangedError: If its week changed since the pack was drafted.
    """
    stored = _finalisable(state, program_id, run_id)
    pack = None if pack_builder is None else pack_builder(stored)
    finalised_at = clock.now()
    final_folder = run_store.finalise_run(
        stored.record,
        signals=stored.signals,
        facts=stored.facts,
        finalised_at=finalised_at,
        pack_files={} if pack is None else pack.files,
    )
    if pack is not None:  # before the run counts as final: the next week reads them together
        state.record_pack_actions(stored.record, pack.open_actions)
    state.record_finalisation(stored.record, finalised_at)
    logger.info(
        "Run %s finalised",
        run_id,
        extra={"run_id": run_id, "program_id": program_id, "week": stored.record.week},
    )
    return FinalisedRun(
        record=stored.record,
        final_folder=final_folder,
        finalised_at=finalised_at,
        pack_files=() if pack is None else tuple(pack.files),
    )
