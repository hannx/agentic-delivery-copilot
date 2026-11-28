"""Run folders on disk: ``<runs_root>/<program_id>/<run_id>/`` (AD-14).

Folder names come only from a validated run record, are checked against a simple-name
pattern again here, and the folder must resolve inside the runs root. An existing folder
is never overwritten.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Final

from delivery_contracts.program_config import SIMPLE_NAME_PATTERN
from delivery_copilot.domain.errors import RunFolderExistsError
from delivery_copilot.domain.runs import RunRecord

RUN_RECORD_FILE: Final = "run.json"
REVIEW_FOLDER: Final = "review"
_SIMPLE_NAME: Final = re.compile(SIMPLE_NAME_PATTERN)


def _checked_name(name: str) -> str:
    if not _SIMPLE_NAME.fullmatch(name):
        msg = f"{name!r} is not a simple name"
        raise ValueError(msg)
    return name


class FileRunStore:
    """Writes run folders under one runs root."""

    def __init__(self, runs_root: Path) -> None:
        """Store runs under ``runs_root``, created on first use."""
        self.runs_root = runs_root

    def create_run(self, record: RunRecord) -> Path:
        """Create the run folder with ``review/`` and ``run.json``; return the folder.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
            RunFolderExistsError: If the run folder already exists.
        """
        program = _checked_name(record.program_id)
        run_id = _checked_name(record.run_id)
        self.runs_root.mkdir(parents=True, exist_ok=True)
        root = self.runs_root.resolve()
        folder = (root / program / run_id).resolve()
        if not folder.is_relative_to(root):
            msg = f"run folder for {program}/{run_id} resolves outside {root}"
            raise ValueError(msg)
        folder.parent.mkdir(parents=True, exist_ok=True)
        try:
            folder.mkdir()
        except FileExistsError as error:
            msg = f"run folder {folder} already exists; runs are never overwritten"
            raise RunFolderExistsError(msg) from error
        (folder / REVIEW_FOLDER).mkdir()
        (folder / RUN_RECORD_FILE).write_text(
            record.model_dump_json(indent=2) + "\n", encoding="utf-8"
        )
        return folder
