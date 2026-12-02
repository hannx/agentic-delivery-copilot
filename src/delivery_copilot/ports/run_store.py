"""RunStorePort: the only writer of run folders (AD-14)."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Protocol

from delivery_contracts.facts import Fact
from delivery_copilot.domain.followup import FollowupRecord
from delivery_copilot.domain.history import TrackedSignal
from delivery_copilot.domain.runs import RunRecord


class RunStorePort(Protocol):
    """Creates and writes run folders under ``runs/<program>/<run_id>/``."""

    def run_folder(self, record: RunRecord) -> Path:
        """Return the run's folder, whether or not it exists yet; nothing is created.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
        """
        ...

    def create_run(self, record: RunRecord) -> Path:
        """Create the run's folder with its ``review/`` subfolder and run record.

        Returns:
            The run folder.

        Raises:
            RunFolderExistsError: If the folder exists; it is never overwritten.
        """
        ...

    def write_run_report(self, record: RunRecord, html: str) -> Path:
        """Write the run's Run Report page into its ``review/`` folder.

        Returns:
            The written page.
        """
        ...

    def read_run_report(self, record: RunRecord) -> str:
        """Return the run's Run Report page in review, to regenerate one section of it.

        Raises:
            RunNotInReviewError: If the run has no Run Report page in review.
        """
        ...

    def finalise_run(
        self,
        record: RunRecord,
        *,
        signals: Sequence[TrackedSignal],
        facts: Sequence[Fact],
        finalised_at: datetime,
    ) -> Path:
        """Write the run's immutable ``final/`` folder and remove its ``review/`` folder.

        ``final/`` holds the Run Report page from review, the run's Fact Registry (every fact
        in full), the Signals and a manifest with the SHA-256 of each file; its files are read-only.

        Returns:
            The ``final/`` folder.

        Raises:
            RunFolderExistsError: If ``final/`` already exists; it is never overwritten.
            RunNotInReviewError: If the run has no Run Report page in review.
        """
        ...


class FollowupRunStorePort(Protocol):
    """Names a run's folder and writes its Follow-up folders (Story 6.2)."""

    def run_folder(self, record: RunRecord) -> Path:
        """Return the run's folder, whether or not it exists yet; nothing is created."""
        ...

    def followup_folder(self, record: RunRecord, followup_id: str) -> Path:
        """Return the Follow-up's folder ``followups/<followup_id>`` of the run, not created."""
        ...

    def write_followup(
        self,
        record: RunRecord,
        followup: FollowupRecord,
        *,
        html: str,
        facts: Sequence[Fact],
    ) -> Path:
        """Write the Follow-up's page and record into ``followups/<id>/``; return the page.

        Nothing in the run's ``review/`` or ``final/`` folder is touched.

        Raises:
            UnknownRunError: If the run has no folder.
            RunFolderExistsError: If the Follow-up's folder exists; it is never overwritten.
        """
        ...
