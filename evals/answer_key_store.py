"""Load a seed's answer key and its optional additions (FR-49, AD-3).

A legitimate finding the generator did not seed may be added to the answer key only with a
logged reason: ``<seed>/additions.json`` holds ``{"additions": [...]}``, each entry a
non-blank ``reason``, a week range ``{"first": a, "last": b}`` and the expected ``signal``.
Each addition is merged into the Signals of those weeks and the merged key is validated again.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Self

from pydantic import ValidationError, model_validator

from delivery_contracts.answer_key import AnswerKey, ExpectedSignal
from delivery_contracts.base import ContractModel, Text, Week
from evals.errors import AnswerKeyError

DEFAULT_ANSWER_KEYS_DIR: Final = Path(__file__).resolve().parent / "answer_keys"
"""Where ``<seed>/answer_key.json`` files live."""
ANSWER_KEY_FILE: Final = "answer_key.json"
ADDITIONS_FILE: Final = "additions.json"


class WeekRange(ContractModel):
    """Program weeks ``first`` to ``last``, both included."""

    first: Week
    last: Week

    @model_validator(mode="after")
    def _check_order(self) -> Self:
        if self.first > self.last:
            msg = "the first week must not be after the last week"
            raise ValueError(msg)
        return self


class AnswerKeyAddition(ContractModel):
    """An expected Signal added to the answer key, with the reason it was added."""

    reason: Text
    weeks: WeekRange
    signal: ExpectedSignal


class AnswerKeyAdditions(ContractModel):
    """The ``additions.json`` file of a seed."""

    additions: tuple[AnswerKeyAddition, ...] = ()


@dataclass(frozen=True)
class LoadedAnswerKey:
    """A seed's answer key with its additions merged in, and the additions themselves."""

    key: AnswerKey
    additions: tuple[AnswerKeyAddition, ...]


def _describe(error: ValidationError) -> str:
    return "; ".join(
        f"{'.'.join(str(part) for part in detail['loc']) or '<file>'}: {detail['msg']}"
        for detail in error.errors()
    )


def _read_json(path: Path) -> object:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as error:
        msg = f"{path} cannot be read: {error.strerror}"
        raise AnswerKeyError(msg) from error
    try:
        return json.loads(text)
    except json.JSONDecodeError as error:
        msg = f"{path} is not valid JSON: {error.msg} (line {error.lineno})"
        raise AnswerKeyError(msg) from error


def _merge(key: AnswerKey, additions: tuple[AnswerKeyAddition, ...], path: Path) -> AnswerKey:
    weeks = {weekly.week for weekly in key.weeks}
    for addition in additions:
        for week in (addition.weeks.first, addition.weeks.last):
            if week not in weeks:
                msg = f"{path}: week {week} is not in the answer key"
                raise AnswerKeyError(msg)
    raw = key.model_dump(mode="json")
    for weekly in raw["weeks"]:
        weekly["signals"] += [
            addition.signal.model_dump(mode="json")
            for addition in additions
            if addition.weeks.first <= weekly["week"] <= addition.weeks.last
        ]
    try:
        return AnswerKey.model_validate(raw)
    except ValidationError as error:
        msg = f"{path}: the answer key with these additions is invalid: {_describe(error)}"
        raise AnswerKeyError(msg) from error


def load_answer_key(seed_dir: Path) -> LoadedAnswerKey:
    """Return the answer key in ``seed_dir`` with its additions, if any, merged in.

    Raises:
        AnswerKeyError: If the key cannot be read or is invalid, or an addition is invalid
            (blank reason, bad week range, or a Signal the merged key refuses); the message
            names the file.
    """
    key_path = seed_dir / ANSWER_KEY_FILE
    try:
        key = AnswerKey.model_validate(_read_json(key_path))
    except ValidationError as error:
        msg = f"{key_path} is invalid: {_describe(error)}"
        raise AnswerKeyError(msg) from error
    additions_path = seed_dir / ADDITIONS_FILE
    if not additions_path.exists():
        return LoadedAnswerKey(key=key, additions=())
    try:
        additions = AnswerKeyAdditions.model_validate(_read_json(additions_path)).additions
    except ValidationError as error:
        msg = f"{additions_path} is invalid: {_describe(error)}"
        raise AnswerKeyError(msg) from error
    return LoadedAnswerKey(key=_merge(key, additions, additions_path), additions=additions)
