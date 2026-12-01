"""Prompt leakage check: no prompt or Skill file may hold an answer key's specifics (FR-70).

A prompt that names a storyline, a Work Item or a figure from an answer key would let the
copilot pass the eval by memory rather than by reading the week. Every answer key under
``evals/answer_keys/`` (the development key; the held-out key once committed) gives a set of
forbidden strings: storyline names, the follow-up question, every source ID it anchors to
and every finance figure long enough to be specific. Each file under the scanned folder is
searched (names and IDs ignoring case, figures as whole numbers); a hit names the file and
the string.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final

from delivery_contracts.answer_key import AnswerKey, SignalAnchors

ANSWER_KEYS_DIR: Final = Path(__file__).resolve().parent / "answer_keys"
"""Where the answer keys live: ``<seed>/answer_key.json``."""
ANSWER_KEY_FILE: Final = "answer_key.json"
MIN_FIGURE_DIGITS: Final = 4
"""A figure is forbidden only from four digits up; shorter numbers appear in any text."""
SKIPPED_PARTS: Final = frozenset({"__pycache__"})
_NUMBER: Final = re.compile(r"^[\d.,]+$")


class PromptLeakError(AssertionError):
    """A prompt or Skill file holds a storyline-specific string of an answer key."""


@dataclass(frozen=True)
class Leak:
    """One forbidden string found in one file (path relative to the scanned folder)."""

    path: str
    string: str


def load_answer_keys(folder: Path = ANSWER_KEYS_DIR) -> tuple[AnswerKey, ...]:
    """Return every answer key under ``folder``, in folder order."""
    return tuple(
        AnswerKey.model_validate(json.loads(path.read_text(encoding="utf-8")))
        for path in sorted(folder.glob(f"*/{ANSWER_KEY_FILE}"))
    )


def _anchor_ids(anchors: SignalAnchors) -> Iterator[str]:
    for name in type(anchors).model_fields:
        yield from getattr(anchors, name)


def _figure_forms(value: Decimal) -> Iterator[str]:
    """The ways a figure may be written: as stored, without trailing zeros, with commas."""
    forms = (str(value), f"{value.normalize():f}", f"{value:,}", f"{value.normalize():,f}")
    for form in dict.fromkeys(forms):
        if sum(character.isdigit() for character in form) >= MIN_FIGURE_DIGITS:
            yield form


def _figures(key: AnswerKey) -> Iterator[Decimal]:
    for week in key.weeks:
        if week.finance is None:
            continue
        for figures in (week.finance, *week.finance.evm):
            for name in type(figures).model_fields:
                value = getattr(figures, name)
                if isinstance(value, Decimal):
                    yield value


def forbidden_strings(key: AnswerKey) -> frozenset[str]:
    """Return the storyline names, source IDs and figures of an answer key."""
    found: set[str] = {storyline.name for storyline in key.storylines}
    found.add(key.follow_up.question)
    found.update(key.follow_up.pareto_sku_ids)
    for week in key.weeks:
        for _, item in week.detected_items():
            anchors = getattr(item, "anchors", None)
            if isinstance(anchors, SignalAnchors):
                found.update(_anchor_ids(anchors))
        for defect in week.data_defects:
            found.update((*defect.work_item_ids, *defect.drawdown_ids))
        found.update(rag.subject_id for rag in week.rag_statuses)
    for value in _figures(key):
        found.update(_figure_forms(value))
    return frozenset(found)


def _occurs(string: str, text: str) -> bool:
    if not _NUMBER.fullmatch(string):
        return string.casefold() in text.casefold()
    return re.search(rf"(?<![\d.,]){re.escape(string)}(?!\d|[.,]\d)", text) is not None


def find_leaks(files: Iterable[Path], forbidden: Iterable[str], *, root: Path) -> tuple[Leak, ...]:
    """Return each forbidden string found in each file, by file then string."""
    strings = sorted(set(forbidden))
    leaks: list[Leak] = []
    for path in sorted(files):
        text = path.read_text(encoding="utf-8", errors="replace")
        relative = path.relative_to(root).as_posix()
        leaks += [Leak(relative, string) for string in strings if _occurs(string, text)]
    return tuple(leaks)


def _scanned_files(folder: Path) -> Iterator[Path]:
    for path in folder.rglob("*"):
        if path.is_file() and not SKIPPED_PARTS & set(path.parts) and path.suffix != ".pyc":
            yield path


def check_no_leaks(folder: Path, answer_keys_dir: Path = ANSWER_KEYS_DIR) -> None:
    """Fail if any file under ``folder`` holds a forbidden string of any answer key.

    Raises:
        PromptLeakError: Naming each file and string found, or if no answer key is found.
    """
    keys = load_answer_keys(answer_keys_dir)
    if not keys:
        msg = f"no answer key found under {answer_keys_dir.name}/"
        raise PromptLeakError(msg)
    forbidden = frozenset().union(*(forbidden_strings(key) for key in keys))
    leaks = find_leaks(_scanned_files(folder), forbidden, root=folder)
    if leaks:
        lines = "\n".join(f"  {leak.path}: {leak.string!r}" for leak in leaks)
        msg = f"prompt or Skill files hold answer-key strings:\n{lines}"
        raise PromptLeakError(msg)
