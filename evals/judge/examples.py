"""The calibration examples, the author's labels and the judge's scores (``evals/golden/judge/``).

An example's ID comes from its content, so the same text is one example wherever it was
found and a label can never end up on a different text. Each file is written whole and put
in place in one step, after every label and every score.
"""

from __future__ import annotations

import json
import os
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Final, Self

from pydantic import Field, ValidationError, model_validator

from delivery_contracts.base import ContractModel
from evals.errors import EvalFileError
from evals.judge.items import JudgeItem
from evals.judge.port import ScoreValue
from evals.judge.rubrics import RubricId, short_hash

DEFAULT_JUDGE_DIR: Final = Path(__file__).resolve().parents[1] / "golden" / "judge"
EXAMPLES_FILE: Final = "examples.json"
LABELS_FILE: Final = "labels.json"
SCORES_FILE: Final = "scores.json"


class JudgeDataError(EvalFileError):
    """A stored judge file cannot be read, is invalid or cannot be written."""


def item_id(item: JudgeItem) -> str:
    """The ID of ``item``: its rubric and a hash of its rubric, text and evidence."""
    content = json.dumps([item.rubric.value, item.text, item.evidence])
    return f"{item.rubric.value}-{short_hash(content)}"


class Example(ContractModel):
    """One piece of real agent output to label, and where it was found."""

    example_id: str
    item: JudgeItem
    source: str

    @model_validator(mode="after")
    def _id_matches_the_content(self) -> Self:
        """A label belongs to exactly this text."""
        if self.example_id != item_id(self.item):
            msg = "the example's text does not match its ID"
            raise ValueError(msg)
        return self

    @classmethod
    def from_item(cls, item: JudgeItem, source: str) -> Example:
        """Return ``item`` as an example."""
        return cls(example_id=item_id(item), item=item, source=source)


class Label(ContractModel):
    """The author's score of one example, with the rubric text it was made with."""

    example_id: str
    rubric_version: str
    score: ScoreValue


class ScoreRecord(ContractModel):
    """What the judge said about one item, or why it has no score."""

    item_id: str
    repeat: int | None = None
    """The eval repeat the item is from; None for a calibration example."""
    rubric: RubricId
    rubric_version: str
    judge_version: str
    """The judge's model and prompt (``prompting.judge_version``)."""
    score: ScoreValue | None
    """None when the judge gave no valid score."""
    reason: str
    """The judge's reason, or why there is no score."""
    cost_usd: Decimal | None = Field(default=None, ge=0)
    trace_link: str | None = None

    def is_current(self, rubric_version: str, judge_version: str) -> bool:
        """Whether the rubric, model and prompt are still the ones it was made with."""
        return (self.rubric_version, self.judge_version) == (rubric_version, judge_version)


@dataclass(frozen=True)
class RecordFile[M: ContractModel]:
    """A JSON file holding a list of ``model`` records."""

    path: Path
    model: type[M]

    def load(self) -> tuple[M, ...]:
        """Return the records; none when the file does not exist.

        Raises:
            JudgeDataError: If the file cannot be read or a record is invalid.
        """
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(raw, list):
                raise TypeError("not a list")
            return tuple(self.model.model_validate(record) for record in raw)
        except FileNotFoundError:
            return ()
        except ValidationError as error:
            detail = error.errors()[0]
            where = ".".join(str(part) for part in detail["loc"])
            msg = f"judge file {self.path} is invalid: {where or 'record'}: {detail['msg']}"
            raise JudgeDataError(msg, self.path) from error
        except (OSError, ValueError, TypeError) as error:
            msg = f"judge file {self.path} cannot be read ({type(error).__name__})"
            raise JudgeDataError(msg, self.path) from error

    def save(self, records: Iterable[M]) -> None:
        """Replace the file's records in one step.

        Raises:
            JudgeDataError: If the file cannot be written; the old file is then unchanged.
        """
        dumped = [record.model_dump(mode="json") for record in records]
        text = json.dumps(dumped, indent=2, ensure_ascii=False) + "\n"
        temporary = self.path.with_name(f".{self.path.name}.tmp")
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, self.path)
        except OSError as error:
            msg = f"judge file {self.path} cannot be written: {error.strerror}"
            raise JudgeDataError(msg, self.path) from error


@dataclass(frozen=True)
class JudgeData:
    """Everything stored for calibration."""

    examples: tuple[Example, ...] = ()
    labels: tuple[Label, ...] = ()
    scores: tuple[ScoreRecord, ...] = ()


@dataclass(frozen=True)
class JudgeStore:
    """The calibration files of one folder."""

    folder: Path = DEFAULT_JUDGE_DIR

    @property
    def examples(self) -> RecordFile[Example]:
        """The examples to label."""
        return RecordFile(self.folder / EXAMPLES_FILE, Example)

    @property
    def labels(self) -> RecordFile[Label]:
        """The author's labels."""
        return RecordFile(self.folder / LABELS_FILE, Label)

    @property
    def scores(self) -> RecordFile[ScoreRecord]:
        """The judge's scores of the labelled examples."""
        return RecordFile(self.folder / SCORES_FILE, ScoreRecord)

    def load(self) -> JudgeData:
        """Return everything stored.

        Raises:
            JudgeDataError: As :meth:`RecordFile.load`.
        """
        return JudgeData(self.examples.load(), self.labels.load(), self.scores.load())


def spread[T](items: Sequence[T], count: int) -> list[T]:
    """Return ``count`` of ``items`` evenly spaced in order; all of them if there are fewer."""
    if len(items) <= count:
        return list(items)
    return [items[index * len(items) // count] for index in range(count)]


def choose_examples(
    candidates: Iterable[Example],
    existing: Sequence[Example],
    sizes: Mapping[RubricId, int],
    rejected: Iterable[Example] = (),
    max_rejected: int = 0,
) -> tuple[Example, ...]:
    """Return ``existing`` plus new examples, up to the size given for each rubric.

    Of the Claims the support verifier ``rejected``, at most ``max_rejected`` are among them.
    The new ones are spread out over the candidates in the order given; a text already
    chosen is never taken twice.
    """
    refused = {example.example_id: example for example in rejected}
    known = {example.example_id for example in existing}
    others: dict[str, Example] = {}
    for candidate in candidates:
        if candidate.example_id not in known | refused.keys():
            others.setdefault(candidate.example_id, candidate)
    left = max(max_rejected - len(known & refused.keys()), 0)
    new_refused = [example for key, example in refused.items() if key not in known]
    chosen = list(existing)
    for rubric in RubricId:
        room = max(sizes[rubric] - sum(e.item.rubric is rubric for e in existing), 0)
        taken = spread([e for e in new_refused if e.item.rubric is rubric], min(left, room))
        found = [example for example in others.values() if example.item.rubric is rubric]
        chosen += taken + spread(found, room - len(taken))
    return tuple(chosen)
