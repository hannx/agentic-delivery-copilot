"""Run folders on disk: ``<runs_root>/<program_id>/<run_id>/`` (AD-14).

Folder names come only from a validated run record, are checked against a simple-name
pattern again here, and the folder must resolve inside the runs root. An existing folder
is never overwritten.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import tempfile
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path
from typing import Final

from delivery_contracts.facts import Fact
from delivery_contracts.program_config import SIMPLE_NAME_PATTERN
from delivery_copilot.domain.errors import RunFolderExistsError, RunNotInReviewError
from delivery_copilot.domain.history import TrackedSignal
from delivery_copilot.domain.runs import RunRecord

RUN_RECORD_FILE: Final = "run.json"
REVIEW_FOLDER: Final = "review"
FINAL_FOLDER: Final = "final"
RUN_REPORT_FILE: Final = "run-report.html"
FACT_REGISTRY_FILE: Final = "fact-registry.json"
SIGNALS_FILE: Final = "signals.json"
MANIFEST_FILE: Final = "manifest.json"
FINAL_STATUS: Final = "final"
_TEMPORARY_PREFIX: Final = ".final-"
_READ_ONLY: Final = stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH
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

    def _folder(self, record: RunRecord) -> Path:
        """Return the run's folder, checked to be simple names inside the runs root."""
        program = _checked_name(record.program_id)
        run_id = _checked_name(record.run_id)
        root = self.runs_root.resolve()
        folder = (root / program / run_id).resolve()
        if not folder.is_relative_to(root):
            msg = f"run folder for {program}/{run_id} resolves outside {root}"
            raise ValueError(msg)
        return folder

    def run_folder(self, record: RunRecord) -> Path:
        """Return the run's folder without creating it.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
        """
        return self._folder(record)

    def create_run(self, record: RunRecord) -> Path:
        """Create the run folder with ``review/`` and ``run.json``; return the folder.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
            RunFolderExistsError: If the run folder already exists.
        """
        folder = self._folder(record)
        self.runs_root.mkdir(parents=True, exist_ok=True)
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

    def write_run_report(self, record: RunRecord, html: str) -> Path:
        """Write ``html`` as ``review/run-report.html`` of the run; return its path.

        A draft in review is replaced by the newer page.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
            FileNotFoundError: If the run's ``review/`` folder does not exist.
        """
        path = self._folder(record) / REVIEW_FOLDER / RUN_REPORT_FILE
        path.write_text(html, encoding="utf-8")
        return path

    def read_run_report(self, record: RunRecord) -> str:
        """Return the run's Run Report page in review.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
            RunNotInReviewError: If ``review/run-report.html`` does not exist.
        """
        path = self._folder(record) / REVIEW_FOLDER / RUN_REPORT_FILE
        try:
            return path.read_text(encoding="utf-8")
        except FileNotFoundError as error:
            msg = f"run {record.run_id} has no Run Report page in review"
            raise RunNotInReviewError(msg) from error

    def finalise_run(
        self,
        record: RunRecord,
        *,
        signals: Sequence[TrackedSignal],
        facts: Sequence[Fact],
        finalised_at: datetime,
    ) -> Path:
        """Write ``final/`` through a temporary folder renamed into place; delete ``review/``.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
            RunFolderExistsError: If ``final/`` already exists.
            RunNotInReviewError: If ``review/run-report.html`` does not exist.
        """
        folder = self._folder(record)
        final = folder / FINAL_FOLDER
        if final.exists():
            msg = f"final folder {final} already exists; a final run is never overwritten"
            raise RunFolderExistsError(msg)
        review = folder / REVIEW_FOLDER
        try:
            page = (review / RUN_REPORT_FILE).read_bytes()
        except FileNotFoundError as error:
            msg = f"run {record.run_id} has no Run Report page in review, so it cannot be finalised"
            raise RunNotInReviewError(msg) from error
        temporary = Path(tempfile.mkdtemp(prefix=_TEMPORARY_PREFIX, dir=folder))
        try:
            _write_final_files(
                temporary,
                record=record,
                page=page,
                signals=signals,
                facts=facts,
                finalised_at=finalised_at,
            )
            temporary.rename(final)
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
        shutil.rmtree(review)
        return final


def _json_bytes(payload: object) -> bytes:
    return (json.dumps(payload, indent=2, ensure_ascii=False) + "\n").encode("utf-8")


def _write_final_files(  # noqa: PLR0913  # the run and each part of its final record
    folder: Path,
    *,
    record: RunRecord,
    page: bytes,
    signals: Sequence[TrackedSignal],
    facts: Sequence[Fact],
    finalised_at: datetime,
) -> None:
    files = {
        RUN_REPORT_FILE: page,
        FACT_REGISTRY_FILE: _json_bytes(
            {
                "run_id": record.run_id,
                "facts": [fact.model_dump(mode="json") for fact in facts],
            }
        ),
        SIGNALS_FILE: _json_bytes(
            {
                "run_id": record.run_id,
                "signals": [
                    {
                        "status": tracked.status.value,
                        "signal": tracked.signal.model_dump(mode="json"),
                    }
                    for tracked in signals
                ],
            }
        ),
    }
    manifest = {
        "run_id": record.run_id,
        "program_id": record.program_id,
        "week": record.week,
        "status": FINAL_STATUS,
        "finalised_at": finalised_at.isoformat(),
        "files": {name: hashlib.sha256(content).hexdigest() for name, content in files.items()},
    }
    files[MANIFEST_FILE] = _json_bytes(manifest)
    for name, content in files.items():
        path = folder / name
        path.write_bytes(content)
        path.chmod(_READ_ONLY)
