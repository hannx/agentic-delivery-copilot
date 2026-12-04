"""The judge's rubrics: plain-language Markdown files the owner reviews (``evals/rubrics/``).

A rubric's version is a hash of its text without the status line: approving a rubric keeps
the labels made with it, changing its wording does not.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Final

from evals.errors import EvalFileError

DEFAULT_RUBRICS_DIR: Final = Path(__file__).resolve().parents[1] / "rubrics"
STATUS_PREFIX: Final = "Status:"
TITLE_PREFIX: Final = "# "
VERSION_LENGTH: Final = 12


class RubricId(StrEnum):
    """What the judge scores; the value is the rubric's file name."""

    CLAIM_SUPPORT = "claim_support"
    RISK_DESCRIPTION = "risk_description"
    RUN_REPORT_TONE = "run_report_tone"
    STEERCO_PACK_TONE = "steerco_pack_tone"


class RubricStatus(StrEnum):
    """Whether the owner has approved the rubric's text."""

    DRAFT = "Draft for owner review"
    APPROVED = "Approved by owner"


@dataclass(frozen=True)
class Rubric:
    """One rubric: its text without the title and status lines, and the text's version."""

    rubric_id: RubricId
    title: str
    text: str
    status: RubricStatus
    version: str


def short_hash(text: str) -> str:
    """The first characters of the SHA-256 of ``text``: a version that changes with it."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:VERSION_LENGTH]


def load_rubric(rubric_id: RubricId, folder: Path = DEFAULT_RUBRICS_DIR) -> Rubric:
    """Return the rubric ``rubric_id`` in ``folder``.

    Raises:
        EvalFileError: If the file cannot be read, has no title, or does not have exactly
            one status line with a known status.
    """
    path = folder / f"{rubric_id.value}.md"
    try:
        lines = [line.rstrip() for line in path.read_text(encoding="utf-8").splitlines()]
    except (OSError, UnicodeDecodeError) as error:
        msg = f"rubric {path} cannot be read ({type(error).__name__})"
        raise EvalFileError(msg, path) from error
    found = [line.removeprefix(STATUS_PREFIX).strip() for line in lines if _is_status(line)]
    if len(found) != 1 or found[0] not in set(RubricStatus):
        known = " or ".join(f'"{STATUS_PREFIX} {status.value}"' for status in RubricStatus)
        msg = f"rubric {path} must have exactly one status line: {known}"
        raise EvalFileError(msg, path)
    title, *body = [line for line in lines if not _is_status(line)] or [""]
    text = "\n".join(body).strip()
    if not title.startswith(TITLE_PREFIX) or not text:
        msg = f"rubric {path} must start with a title line ('# ...') followed by its text"
        raise EvalFileError(msg, path)
    return Rubric(
        rubric_id=rubric_id,
        title=title.removeprefix(TITLE_PREFIX).strip(),
        text=text,
        status=RubricStatus(found[0]),
        version=short_hash(f"{title}\n{text}"),
    )


def _is_status(line: str) -> bool:
    return line.startswith(STATUS_PREFIX)


def load_rubrics(folder: Path = DEFAULT_RUBRICS_DIR) -> dict[RubricId, Rubric]:
    """Return every rubric in ``folder``, in :class:`RubricId` order.

    Raises:
        EvalFileError: As :func:`load_rubric`.
    """
    return {rubric_id: load_rubric(rubric_id, folder) for rubric_id in RubricId}
