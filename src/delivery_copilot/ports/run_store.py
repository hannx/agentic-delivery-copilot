"""RunStorePort: the only writer of run folders (AD-14)."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol

from delivery_copilot.domain.runs import RunRecord


class RunStorePort(Protocol):
    """Creates and writes run folders under ``runs/<program>/<run_id>/``."""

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
