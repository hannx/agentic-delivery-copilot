"""StatePort: the append-only memory of a Program's runs across weeks (FR-73, AD-4, AD-14).

It only inserts and queries; nothing recorded is ever changed or deleted. It also holds the
Program's Error Log (AD-17), each run's Review Items and Overrides (FR-25) and its Follow-up
Runs with the facts they added (Story 6.2), the errors the DM reports (Story 5.8) and each
final SteerCo Pack's action list (Story 5.3) and each run's pack edit log (Story 5.6). A
run's status is ``final`` when a finalisation is recorded for it, else ``review``.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Protocol

from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.facts import Fact
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.domain.history import PreviousWeek, RunHistory, StoredRun
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.overrides import Override, ReviewItem
from delivery_copilot.domain.pack_versions import PackEditEntry, PackEditLog
from delivery_copilot.domain.runs import RunRecord


class ErrorLogPort(Protocol):
    """Appends Error Log entries and lists a run's entries (AD-17).

    Entries are written while a run is still going, before the run itself is recorded.
    """

    def record_error(self, entry: ErrorLogEntry) -> None:
        """Append ``entry`` to its Program's Error Log.

        Raises:
            StateError: If the entry cannot be written.
        """
        ...

    def error_log(self, program_id: str, run_id: str) -> tuple[ErrorLogEntry, ...]:
        """Return the entries of run ``run_id`` of the Program, in the order written."""
        ...


class StatePort(ErrorLogPort, Protocol):
    """Records completed runs and finalisations of a Program, and answers queries on them."""

    def previous_final(self, program_id: str, week: int) -> PreviousWeek | None:
        """Return the previous final week of a run of ``week``, or None if there is none.

        That is the latest final run of the Program with a week before ``week``.
        """
        ...

    def record_run(self, record: RunRecord, history: RunHistory, facts: Iterable[Fact]) -> None:
        """Insert a completed run, its Signals with status and all its facts, in one go.

        Raises:
            StateError: If the run cannot be recorded, e.g. its ID is already recorded.
        """
        ...

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        """Return the recorded run ``run_id`` of the Program, or None if there is none."""
        ...

    def final_run_of_week(self, program_id: str, week: int) -> str | None:
        """Return the ID of the final run of ``week``, or None while the week has none."""
        ...

    def latest_final_before(self, program_id: str, week: int) -> str | None:
        """Return the ID of the latest final run with a week before ``week``, or None."""
        ...

    def record_finalisation(self, record: RunRecord, finalised_at: datetime) -> None:
        """Record that the run is final.

        Raises:
            StateError: If the run or its week is already final.
        """
        ...

    def record_review_items(self, record: RunRecord, items: Sequence[ReviewItem]) -> None:
        """Insert the Review Items of a recorded run, in order, in one go.

        Raises:
            StateError: If the run is not recorded or already has Review Items.
        """
        ...

    def review_items(self, program_id: str, run_id: str) -> tuple[ReviewItem, ...]:
        """Return the Review Items of run ``run_id`` in order; none if it has none."""
        ...

    def record_override(self, override: Override) -> None:
        """Append ``override`` to its run's Overrides.

        Raises:
            StateError: If its run is not recorded or it cannot be written.
        """
        ...

    def overrides(self, program_id: str, run_id: str) -> tuple[Override, ...]:
        """Return the Overrides of run ``run_id`` in the order recorded."""
        ...

    def record_number_justification(self, justification: NumberJustification) -> None:
        """Append ``justification`` to its run's justified pack numbers (Story 5.7).

        Raises:
            StateError: If its run is not recorded or it cannot be written.
        """
        ...

    def number_justifications(
        self, program_id: str, run_id: str
    ) -> tuple[NumberJustification, ...]:
        """Return the justified pack numbers of run ``run_id`` in the order recorded."""
        ...


class FollowupStatePort(ErrorLogPort, Protocol):
    """Reads a recorded run and records its Follow-up Runs, append-only (Story 6.2)."""

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        """Return the recorded run ``run_id`` of the Program, or None if there is none."""
        ...

    def record_followup(self, followup: FollowupRecord, facts: Sequence[Fact]) -> None:
        """Insert a Follow-up of a recorded run and the facts it added, in one go.

        Raises:
            StateError: If its run is not recorded, the Follow-up is already recorded, or a
                fact ID is already one of the run's Follow-up facts.
        """
        ...

    def followups(self, program_id: str, run_id: str) -> tuple[FollowupRecord, ...]:
        """Return the Follow-ups of run ``run_id`` in the order asked; none if it has none."""
        ...

    def followup_facts(self, program_id: str, run_id: str) -> tuple[Fact, ...]:
        """Return every fact the Follow-ups of run ``run_id`` added, in the order added."""
        ...


class MissReportStatePort(ErrorLogPort, Protocol):
    """Reads a recorded run, its Review Items and Follow-up facts; appends a miss (Story 5.8)."""

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        """Return the recorded run ``run_id`` of the Program, or None if there is none."""
        ...

    def review_items(self, program_id: str, run_id: str) -> tuple[ReviewItem, ...]:
        """Return the Review Items of run ``run_id`` in order; none if it has none."""
        ...

    def followup_facts(self, program_id: str, run_id: str) -> tuple[Fact, ...]:
        """Return every fact the Follow-ups of run ``run_id`` added, in the order added."""
        ...


class PackActionsStatePort(Protocol):
    """Records a run's SteerCo Pack action list and reads the last final one (Story 5.3).

    The list is recorded when the pack is finalised (Story 5.7); the next week's Pack writer
    reads it as its previous actions.
    """

    def record_pack_actions(self, record: RunRecord, actions: Sequence[PreviousAction]) -> None:
        """Insert the action list of the run's pack, in order, in one go.

        An empty list records nothing, so a later list can still be recorded for the run.

        Raises:
            StateError: If the run is not recorded or its actions are already recorded.
        """
        ...

    def last_final_pack_actions(self, program_id: str, week: int) -> tuple[PreviousAction, ...]:
        """Return the action list of the latest final run before ``week``, in order.

        None is returned as an empty tuple: no final run before the week, or one whose
        pack recorded no actions.
        """
        ...


class PackEditLogPort(Protocol):
    """Appends a run's pack edit-log entries and reads its log (Story 5.6, AD-4, SM-7).

    One entry per pack version, numbered 1, 2, 3 in order; entries are never changed or
    deleted, so the log survives finalisation.
    """

    def record_pack_edit(self, entry: PackEditEntry) -> None:
        """Append ``entry``: the next version of its run's pack.

        Raises:
            StateError: If the run is not recorded, or the entry's version is not the next
                one (it is already logged, or a version would be skipped).
        """
        ...

    def pack_edit_log(self, program_id: str, run_id: str) -> PackEditLog:
        """Return the run's edit log in version order; empty if its pack has no version."""
        ...


class PackEditStatePort(ErrorLogPort, PackEditLogPort, Protocol):
    """Reads a recorded run and its Follow-up facts; writes its edit log and Error Log."""

    def stored_run(self, program_id: str, run_id: str) -> StoredRun | None:
        """Return the recorded run ``run_id`` of the Program, or None if there is none."""
        ...

    def followup_facts(self, program_id: str, run_id: str) -> tuple[Fact, ...]:
        """Return every fact the Follow-ups of run ``run_id`` added, in the order added."""
        ...
