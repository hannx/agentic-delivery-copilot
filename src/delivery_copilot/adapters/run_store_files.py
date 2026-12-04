"""Run folders on disk: ``<runs_root>/<program_id>/<run_id>/`` (AD-14).

Folder names come only from a validated run record, are checked against a simple-name
pattern again here, and the folder must resolve inside the runs root. An existing folder
is never overwritten. A Follow-up Run (Story 6.2) gets its own folder
``<run folder>/followups/<followup_id>/``, created exclusively, beside ``review/`` and
``final/`` and never inside them. The SteerCo Pack's numbered versions (Story 5.6) are
``review/pack/steerco-pack-v<n>.json``, with its ``.pptx`` and ``cover-message-v<n>.txt``
beside it when rendered, each created exclusively.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import stat
import tempfile
from collections.abc import Mapping, Sequence
from datetime import datetime
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from delivery_contracts.facts import Fact
from delivery_contracts.program_config import SIMPLE_NAME_PATTERN
from delivery_copilot.domain.errors import (
    NoPackDraftError,
    RunFolderExistsError,
    RunNotInReviewError,
    UnknownRunError,
)
from delivery_copilot.domain.followup import (
    FOLLOWUP_ID_PATTERN,
    FOLLOWUPS_FOLDER,
    FollowupRecord,
)
from delivery_copilot.domain.history import TrackedSignal
from delivery_copilot.domain.pack_versions import PackVersion, RenderedPack
from delivery_copilot.domain.runs import RunRecord

RUN_RECORD_FILE: Final = "run.json"
REVIEW_FOLDER: Final = "review"
FINAL_FOLDER: Final = "final"
RUN_REPORT_FILE: Final = "run-report.html"
FACT_REGISTRY_FILE: Final = "fact-registry.json"
SIGNALS_FILE: Final = "signals.json"
MANIFEST_FILE: Final = "manifest.json"
FINAL_STATUS: Final = "final"
FOLLOWUP_REPORT_FILE: Final = "followup-report.html"
FOLLOWUP_FILE: Final = "followup.json"
PACK_FOLDER: Final = "pack"
PACK_VERSION_NAME: Final = "steerco-pack-v{version}"
COVER_VERSION_NAME: Final = "cover-message-v{version}.txt"
JSON_SUFFIX: Final = ".json"
PPTX_SUFFIX: Final = ".pptx"
_FOLLOWUP_ID: Final = re.compile(FOLLOWUP_ID_PATTERN)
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

    def followup_folder(self, record: RunRecord, followup_id: str) -> Path:
        """Return the Follow-up's folder ``followups/<followup_id>`` of the run, not created.

        Raises:
            ValueError: If ``followup_id`` is not a Follow-up ID or a run name is not simple.
        """
        if not _FOLLOWUP_ID.fullmatch(followup_id):
            msg = f"{followup_id!r} is not a Follow-up ID"
            raise ValueError(msg)
        return self._folder(record) / FOLLOWUPS_FOLDER / followup_id

    def write_followup(
        self,
        record: RunRecord,
        followup: FollowupRecord,
        *,
        html: str,
        facts: Sequence[Fact],
    ) -> Path:
        """Write the Follow-up's page and ``followup.json`` into its new folder; return the page.

        ``followup.json`` holds the Follow-up record and the facts it added, in full. Nothing
        in ``review/`` or ``final/`` is touched.

        Raises:
            ValueError: If a name is not simple or not a Follow-up ID.
            UnknownRunError: If the run has no folder.
            RunFolderExistsError: If the Follow-up's folder exists; it is never overwritten.
        """
        folder = self.followup_folder(record, followup.followup_id)
        if not self._folder(record).is_dir():
            msg = f"run {record.run_id} has no run folder under {self.runs_root}"
            raise UnknownRunError(msg)
        folder.parent.mkdir(exist_ok=True)
        try:
            folder.mkdir()
        except FileExistsError as error:
            msg = f"Follow-up folder {folder} already exists; it is never overwritten"
            raise RunFolderExistsError(msg) from error
        payload = {
            "followup": followup.model_dump(mode="json"),
            "new_facts": [fact.model_dump(mode="json") for fact in facts],
        }
        with (folder / FOLLOWUP_FILE).open("xb") as file:
            file.write(_json_bytes(payload))
        page = folder / FOLLOWUP_REPORT_FILE
        with page.open("x", encoding="utf-8") as file:
            file.write(html)
        return page

    def pack_version_path(self, record: RunRecord, version: int) -> Path:
        """Return ``review/pack/steerco-pack-v<version>.json`` of the run, not created."""
        name = PACK_VERSION_NAME.format(version=int(version))
        return self._folder(record) / REVIEW_FOLDER / PACK_FOLDER / f"{name}{JSON_SUFFIX}"

    def write_pack_version(
        self, record: RunRecord, version: PackVersion, rendered: RenderedPack | None = None
    ) -> tuple[Path, ...]:
        """Write ``version`` as JSON, and its rendered files beside it; return the files.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
            RunNotInReviewError: If the run has no ``review/`` folder.
            RunFolderExistsError: If a file of the version exists; it is never overwritten.
        """
        path = self.pack_version_path(record, version.version)
        if not path.parent.parent.is_dir():
            msg = f"run {record.run_id} has no review folder, so no pack version is written"
            raise RunNotInReviewError(msg)
        path.parent.mkdir(exist_ok=True)
        files = {path: version.model_dump_json(indent=2).encode("utf-8") + b"\n"}
        if rendered is not None:
            files[path.with_suffix(PPTX_SUFFIX)] = rendered.pptx
            cover = path.with_name(COVER_VERSION_NAME.format(version=version.version))
            files[cover] = rendered.cover_text.encode("utf-8")
        written: list[Path] = []
        try:
            for target, content in files.items():
                try:
                    file = target.open("xb")
                except FileExistsError as error:
                    msg = f"pack version file {target.name} already exists; it is never overwritten"
                    raise RunFolderExistsError(msg) from error
                written.append(target)
                with file:
                    file.write(content)
        except BaseException:
            for done in written:  # no half-written version is left behind
                done.unlink(missing_ok=True)
            raise
        return tuple(written)

    def discard_pack_version(self, record: RunRecord, paths: Sequence[Path]) -> None:
        """Remove the files of a version whose edit-log entry could not be written.

        A file already gone is skipped.

        Raises:
            ValueError: If a path is not a file of the run's ``review/pack/`` folder.
        """
        folder = self._folder(record) / REVIEW_FOLDER / PACK_FOLDER
        for path in paths:
            if path.resolve().parent != folder:
                msg = f"{path.name} is not a pack version file of run {record.run_id}"
                raise ValueError(msg)
        for path in paths:
            path.unlink(missing_ok=True)

    def read_pack_version(self, record: RunRecord, version: int) -> PackVersion:
        """Return ``version`` of the run's pack.

        Raises:
            ValueError: If a name is not simple or the folder would lie outside the root.
            NoPackDraftError: If the version's file does not exist or is not a valid version.
        """
        path = self.pack_version_path(record, version)
        try:
            content = path.read_text(encoding="utf-8")
        except FileNotFoundError as error:
            msg = f"run {record.run_id} has no SteerCo Pack version {version} in review"
            raise NoPackDraftError(msg) from error
        except UnicodeDecodeError as error:
            raise NoPackDraftError(_unreadable(record, version)) from error
        try:
            return PackVersion.model_validate_json(content)
        except ValidationError as error:
            raise NoPackDraftError(_unreadable(record, version)) from error

    def finalise_run(
        self,
        record: RunRecord,
        *,
        signals: Sequence[TrackedSignal],
        facts: Sequence[Fact],
        finalised_at: datetime,
        pack_files: Mapping[str, bytes],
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
                pack_files=pack_files,
            )
            temporary.rename(final)
        except BaseException:
            shutil.rmtree(temporary, ignore_errors=True)
            raise
        shutil.rmtree(review)
        return final


def _checked_file(name: str) -> str:
    """``name`` if it is one plain file name, e.g. ``steerco-pack.pptx``."""
    _checked_name(Path(name).stem)
    if Path(name).name != name:
        msg = f"{name!r} is not a file name"
        raise ValueError(msg)
    return name


def _unreadable(record: RunRecord, version: int) -> str:
    """The message of a version file that cannot be read; its content is never echoed."""
    return f"run {record.run_id} has an unreadable SteerCo Pack version {version} in review"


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
    pack_files: Mapping[str, bytes],
) -> None:
    files = {
        **{_checked_file(name): content for name, content in pack_files.items()},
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
