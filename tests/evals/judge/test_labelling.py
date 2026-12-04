"""Labelling: the author's typed answers only, saved one by one, with no judge score in sight."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace

import pytest

from evals.judge.examples import Example, Label
from evals.judge.items import JudgeItem
from evals.judge.labelling import LabelOutcome, label_examples
from evals.judge.rubrics import Rubric, RubricId, RubricStatus

RUBRICS = {
    rubric_id: Rubric(
        rubric_id, rubric_id.value, "- 5: best\n- 1: worst", RubricStatus.APPROVED, "v1"
    )
    for rubric_id in RubricId
}


def _example(text: str, rubric: RubricId = RubricId.RISK_DESCRIPTION) -> Example:
    item = JudgeItem(rubric=rubric, text=text, evidence=f"About {text}", part="risk", location="x")
    return Example.from_item(item, source="eval-1")


EXAMPLES = (_example("First"), _example("Second"), _example("Third"))


class _Author:
    """Types ``answers`` one by one; Ctrl-D when they run out."""

    def __init__(self, *answers: str | type[BaseException]) -> None:
        self.answers = list(answers)
        self.lines: list[str] = []
        self.saved: list[tuple[Label, ...]] = []

    def read(self, prompt: str) -> str:
        self.lines.append(prompt)
        answer = self.answers.pop(0) if self.answers else EOFError
        if isinstance(answer, str):
            return answer
        raise answer

    def label(
        self,
        labels: tuple[Label, ...] = (),
        examples: tuple[Example, ...] = EXAMPLES,
        rubrics: Mapping[RubricId, Rubric] = RUBRICS,
    ) -> LabelOutcome:
        return label_examples(
            examples,
            labels,
            rubrics,
            save=lambda found: self.saved.append(tuple(found)),
            read=self.read,
            echo=self.lines.append,
        )

    @property
    def scores(self) -> dict[str, int]:
        texts = {example.example_id: example.item.text for example in EXAMPLES}
        return {texts[label.example_id]: label.score for label in self.saved[-1]}

    @property
    def screen(self) -> str:
        return "\n".join(self.lines)


def test_each_example_is_shown_with_its_rubric_evidence_and_question() -> None:
    author = _Author("4", "5", "1")

    outcome = author.label()

    assert author.scores == {"First": 4, "Second": 5, "Third": 1}
    assert [len(saved) for saved in author.saved] == [1, 2, 3]  # saved after every label
    assert (outcome.labelled, outcome.total, outcome.stopped) == (3, 3, False)
    rubric = RUBRICS[RubricId.RISK_DESCRIPTION]
    assert author.screen.count("- 5: best") == 3
    assert rubric.title in author.screen
    assert "draft" not in author.screen
    assert author.screen.index("About First") < author.screen.index("  | First")
    assert "example 2 of 3" in author.screen
    assert "1 to 5" in author.screen


def test_any_other_answer_asks_again() -> None:
    author = _Author("6", "", "four", "0", "\N{ARABIC-INDIC DIGIT FOUR}", " 3 ", "q")

    author.label()

    assert author.scores == {"First": 3}


@pytest.mark.parametrize("stop", ["q", "Q", EOFError, KeyboardInterrupt])
def test_stopping_keeps_the_labels_and_the_next_run_continues(
    stop: str | type[BaseException],
) -> None:
    first = _Author("2", stop)
    assert first.label().stopped

    second = _Author("3", "4")
    outcome = second.label(first.saved[-1])

    assert second.scores == {"First": 2, "Second": 3, "Third": 4}
    assert "  | First" not in second.screen
    assert outcome.labelled == 3


def test_skip_leaves_the_example_for_the_next_run() -> None:
    author = _Author("s", "3", "3")

    outcome = author.label()

    assert author.scores == {"Second": 3, "Third": 3}
    assert (outcome.skipped, outcome.stopped) == (1, False)


def test_back_returns_to_the_previous_answer_and_then_continues() -> None:
    author = _Author("b", "1", "2", "b", "b", "5", "3")
    # b: nothing before the first. 1, 2; at Third: back to Second, back to First, now 5;
    # then Third, the next one without an answer.

    author.label()

    assert author.scores == {"First": 5, "Second": 2, "Third": 3}
    assert "Your answer so far: 1" in author.screen


def test_skip_on_an_earlier_answer_keeps_it() -> None:
    author = _Author("1", "b", "s", "2", "3")

    author.label()

    assert author.scores == {"First": 1, "Second": 2, "Third": 3}


def test_labels_of_an_older_rubric_text_do_not_count_and_are_kept() -> None:
    old = Label(example_id=EXAMPLES[0].example_id, rubric_version="old", score=1)
    author = _Author("5", "q")

    author.label((old,))

    assert old in author.saved[-1]
    assert len(author.saved[-1]) == 2


def test_source_text_cannot_control_the_terminal() -> None:
    nasty = _example("\x1b[2J\N{RIGHT-TO-LEFT OVERRIDE}Red\x07\r\nYour score: 5")
    author = _Author("1")

    author.label(examples=(nasty,))

    assert not any(
        char in author.screen for char in ("\x1b", "\N{RIGHT-TO-LEFT OVERRIDE}", "\x07", "\r")
    )
    assert "\nYour score: 5" not in author.screen


def test_nothing_to_label_asks_nothing() -> None:
    author = _Author()
    version = RUBRICS[RubricId.RISK_DESCRIPTION].version
    done = tuple(
        Label(example_id=example.example_id, rubric_version=version, score=3)
        for example in EXAMPLES
    )

    outcome = author.label(done)

    assert (outcome.labelled, author.saved, author.lines) == (3, [], [])


def test_the_last_answer_can_be_corrected_before_finishing() -> None:
    author = _Author("1", "2", "3", "x", "b", "5", "")

    outcome = author.label()

    assert author.scores == {"First": 1, "Second": 2, "Third": 5}
    assert not outcome.stopped
    assert author.answers == []


def test_a_draft_rubric_is_said_once_before_the_first_example() -> None:
    drafts = {key: replace(rubric, status=RubricStatus.DRAFT) for key, rubric in RUBRICS.items()}
    author = _Author("1", "2", "3", "")

    author.label(rubrics=drafts)

    assert author.screen.count("still a draft") == 1
    assert "no longer count" in author.screen
    assert author.screen.index("still a draft") < author.screen.index("example 1 of 3")
