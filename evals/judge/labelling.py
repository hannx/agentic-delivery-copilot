"""The author's labelling session: read the rubric, then score examples one by one.

A label is only ever what the author types. Nothing here knows the judge's scores, so the
labels stay independent of them. Every label is saved at once; stopping at any point is fine.
"""

from __future__ import annotations

import textwrap
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Final

from evals.judge.examples import Example, Label
from evals.judge.rubrics import Rubric, RubricId, RubricStatus
from evals.judge.text import printable

WIDTH: Final = 92
QUOTE: Final = "  | "
"""Starts every line of shown source text, so it cannot pass for the command's own words."""
SCORES: Final = frozenset("12345")
QUESTION: Final = "Your score, 1 to 5 (s = skip for now, b = back, q = stop): "
FINISH: Final = "That was the last example. Enter = finish, b = correct your last answer: "
ASK_AGAIN: Final = "Please type one number from 1 to 5, or s, b or q."


@dataclass(frozen=True)
class LabelOutcome:
    """Where the labelling stands after a session."""

    labelled: int
    total: int
    skipped: int
    stopped: bool
    """The author stopped before the last example."""


def _wrapped(text: str, prefix: str = "") -> str:
    lines: list[str] = []
    for line in printable(text).splitlines() or [""]:
        lines += textwrap.wrap(
            line, WIDTH, initial_indent=prefix, subsequent_indent=prefix or "   "
        ) or [prefix.rstrip()]
    return "\n".join(lines)


@dataclass
class _Session:
    rubrics: Mapping[RubricId, Rubric]
    examples: Sequence[Example]
    labels: list[Label]
    save: Callable[[Sequence[Label]], None]
    read: Callable[[str], str]
    echo: Callable[[str], None]
    answered: set[int] = field(default_factory=set)
    """Positions in the queue answered or skipped in this session."""

    def version(self, example: Example) -> str:
        return self.rubrics[example.item.rubric].version

    def label_of(self, example: Example) -> Label | None:
        key = (example.example_id, self.version(example))
        return next((x for x in self.labels if (x.example_id, x.rubric_version) == key), None)

    def labelled(self) -> int:
        return sum(self.label_of(example) is not None for example in self.examples)

    def store(self, example: Example, score: int) -> None:
        label = Label(
            example_id=example.example_id, rubric_version=self.version(example), score=score
        )
        previous = self.label_of(example)
        if previous is None:
            self.labels.append(label)
        else:
            self.labels[self.labels.index(previous)] = label
        self.save(self.labels)

    def show(self, example: Example) -> None:
        rubric = self.rubrics[example.item.rubric]
        self.echo(f"\n{'=' * WIDTH}\nHow to score: {rubric.title}\n\n{_wrapped(rubric.text)}")
        same = [item for item in self.examples if item.item.rubric is rubric.rubric_id]
        self.echo(
            f"\n{'-' * WIDTH}\n{rubric.title}, example {same.index(example) + 1} of {len(same)} "
            f"(labelled in all: {self.labelled()} of {len(self.examples)})"
        )
        if example.item.evidence:
            self.echo(f"\nThe evidence:\n{_wrapped(example.item.evidence, QUOTE)}")
        self.echo(f"\nThe text to score:\n{_wrapped(example.item.text, QUOTE)}\n")
        label = self.label_of(example)
        if label is not None:
            self.echo(f"Your answer so far: {label.score} (s keeps it)")

    def warn_of_drafts(self, queue: Sequence[Example]) -> None:
        used = dict.fromkeys(example.item.rubric for example in queue)
        rubrics = [self.rubrics[rubric_id] for rubric_id in used]
        drafts = [rubric.title for rubric in rubrics if rubric.status is RubricStatus.DRAFT]
        if drafts:
            self.echo(
                f"Rubrics that are still a draft: {', '.join(drafts)}. If you reword one later, "
                "the labels made with it no longer count."
            )

    def run(self, queue: Sequence[Example]) -> bool:
        """Ask about ``queue``; return whether the author stopped early."""
        self.warn_of_drafts(queue)
        position: int | None = 0
        while position is not None:
            self.show(queue[position])
            answer = self.ask()
            if answer == "q":
                return True
            if answer == "b":
                if position == 0:
                    self.echo("This is the first example of this session.")
                position = max(position - 1, 0)
                continue
            if answer != "s":
                self.store(queue[position], int(answer))
            self.answered.add(position)
            last = position
            left = (index for index in range(len(queue)) if index not in self.answered)
            position = next(left, None)
            if position is None and self.wants_correction():
                position = last
        return False

    def wants_correction(self) -> bool:
        while True:
            try:
                answer = self.read(FINISH).strip().lower()
            except (EOFError, KeyboardInterrupt):
                return False  # everything is answered and saved
            if answer in {"", "b", "q"}:
                return answer == "b"

    def ask(self) -> str:
        while True:
            answer = self.read(QUESTION).strip().lower()
            if answer in SCORES or answer in {"s", "b", "q"}:
                return answer
            self.echo(ASK_AGAIN)


def label_examples(  # noqa: PLR0913  # what is stored, and the three ways in and out
    examples: Sequence[Example],
    labels: Sequence[Label],
    rubrics: Mapping[RubricId, Rubric],
    *,
    save: Callable[[Sequence[Label]], None],
    read: Callable[[str], str],
    echo: Callable[[str], None],
) -> LabelOutcome:
    """Ask the author to score every example without a label for the current rubric text.

    Args:
        examples: Every example, in the order to show them.
        labels: The stored labels; those of an older rubric text are kept but do not count.
        rubrics: The rubrics.
        save: Stores all labels; called after every answer.
        read: Asks a question and returns what was typed.
        echo: Shows text.
    """
    session = _Session(rubrics, examples, list(labels), save, read, echo)
    queue = [example for example in examples if session.label_of(example) is None]
    try:
        stopped = bool(queue) and session.run(queue)
    except (EOFError, KeyboardInterrupt):
        stopped = True
    done = session.labelled()
    skipped = 0 if stopped else len(examples) - done
    return LabelOutcome(labelled=done, total=len(examples), skipped=skipped, stopped=stopped)
