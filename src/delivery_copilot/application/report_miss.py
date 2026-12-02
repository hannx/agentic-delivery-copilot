"""Record an error the DM caught that the checks missed (FR-45, AD-13, AD-17, Story 5.8).

One handler, :func:`handle_report_miss`, takes the typed :class:`ReportMissCommand`, whatever
channel built it (the CLI now, Slack later). It refuses a run that is not recorded, reloads
the run's week from its recorded source and refuses a week that changed since, and refuses an
item that is not a record, Signal, Review Item or fact of the run (a fact one of its
Follow-up Runs added counts). It then appends one Error
Log entry caught by a person and found by the DM's role. A run in review and a final run are
both accepted (errors are often found after SteerCo); nothing in the run folder is written.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.program_config import SourceConfig
from delivery_copilot.domain.errors import UnknownRunError
from delivery_copilot.domain.followup import check_source_unchanged
from delivery_copilot.domain.miss_reports import (
    ReportMissCommand,
    known_items,
    missed_error_entry,
    require_known_item,
)
from delivery_copilot.ports.clock import Clock
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.state import MissReportStatePort

logger = logging.getLogger(__name__)

SourceFactory = Callable[[SourceConfig], SourcePort]
"""Builds the SourcePort from the run's effective source config."""


async def handle_report_miss(
    command: ReportMissCommand,
    *,
    program_id: str,
    state: MissReportStatePort,
    source_factory: SourceFactory,
    clock: Clock,
) -> ErrorLogEntry:
    """Append the DM's reported miss to the Program's Error Log and return the entry.

    Args:
        command: The run, error type, affected item and note.
        program_id: The run's Program.
        state: Gives the recorded run, its Review Items and its Follow-up facts; appends
            the entry.
        source_factory: Builds the SourcePort from the run's effective source config.
        clock: Gives the time the miss was recorded.

    Raises:
        UnknownRunError: If the run is not recorded for the Program.
        SourceUnavailableError: If the source cannot be reached.
        SourceChangedError: If the reloaded week differs from the run's record.
        UnknownMissItemError: If the item is not known to the run.
        StateError: If the state cannot be read or the entry cannot be written.
    """
    stored = state.stored_run(program_id, command.run_id)
    if stored is None:
        msg = f"run {command.run_id} is not recorded for Program {program_id}; nothing was recorded"
        raise UnknownRunError(msg)
    record = stored.record
    snapshot = await source_factory(record.source).load_week(record.program_id, record.week)
    check_source_unchanged(record, snapshot)
    known = known_items(
        snapshot,
        stored,
        state.review_items(program_id, command.run_id),
        (fact.fact_id for fact in state.followup_facts(program_id, command.run_id)),
    )
    require_known_item(command.item_id, command.run_id, known)
    entry = missed_error_entry(command, program_id, clock.now())
    state.record_error(entry)
    logger.info(  # the note is the DM's text: never logged
        "Miss recorded on run %s: %s",
        entry.run_id,
        entry.error_type.value,
        extra={"run_id": entry.run_id, "error_type": entry.error_type.value},
    )
    return entry
