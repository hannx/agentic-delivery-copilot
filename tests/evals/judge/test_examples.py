"""Calibration examples: content-based IDs, the spread-out choice and the stored files."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.errors import EvalError
from evals.judge.examples import Example, JudgeStore, Label, choose_examples
from evals.judge.items import JudgeItem
from evals.judge.rubrics import RubricId


def _example(text: str, rubric: RubricId = RubricId.RISK_DESCRIPTION, where: str = "a") -> Example:
    item = JudgeItem(rubric=rubric, text=text, part="risk", location=where)
    return Example.from_item(item, source="eval-1, repeat 1, week 1")


def _sizes(count: int) -> dict[RubricId, int]:
    return dict.fromkeys(RubricId, count)


def test_the_id_comes_from_the_content_only() -> None:
    assert _example("Same", where="a").example_id == _example("Same", where="b").example_id
    assert _example("Same").example_id != _example("Other").example_id
    assert _example("Same").example_id != _example("Same", RubricId.CLAIM_SUPPORT).example_id


def test_the_choice_is_spread_out_per_rubric_without_duplicates() -> None:
    # 8 different texts, the first one twice: 4 of 8 gives every second one.
    candidates = [_example("0", where="dup"), *(_example(str(n)) for n in range(8))]
    tone = _example("0", RubricId.RUN_REPORT_TONE)

    chosen = choose_examples([*candidates, tone], existing=(), sizes=_sizes(4))

    assert [example.item.text for example in chosen] == ["0", "2", "4", "6", "0"]
    assert chosen[-1].item.rubric is RubricId.RUN_REPORT_TONE
    assert choose_examples([*candidates, tone], existing=(), sizes=_sizes(4)) == chosen


def test_existing_examples_are_kept_and_topped_up() -> None:
    existing = (_example("kept"),)

    chosen = choose_examples(
        [_example("kept"), _example("a"), _example("b")], existing=existing, sizes=_sizes(2)
    )

    assert [example.item.text for example in chosen] == ["kept", "a"]


def test_some_rejected_claims_are_among_the_examples_but_never_more_than_allowed() -> None:
    final = [_example(f"final {n}", RubricId.CLAIM_SUPPORT) for n in range(9)]
    rejected = [_example(f"rejected {n}", RubricId.CLAIM_SUPPORT) for n in range(5)]
    # A Claim that stayed as it was is in the final output too: it counts as rejected.
    candidates = [*final, rejected[0]]

    chosen = choose_examples(candidates, (), _sizes(6), rejected, max_rejected=2)
    more = choose_examples(candidates, chosen, _sizes(12), rejected, max_rejected=3)

    def count(examples: tuple[Example, ...]) -> tuple[int, int]:
        texts = [example.item.text for example in examples]
        return len(texts), sum(text.startswith("rejected") for text in texts)

    assert count(chosen) == (6, 2)
    assert more[:6] == chosen
    assert count(more) == (12, 3)


def test_the_store_round_trips_and_is_empty_before_the_first_write(tmp_path: Path) -> None:
    store = JudgeStore(tmp_path / "judge")
    assert store.load().examples == ()

    example = _example("Größe")
    label = Label(example_id=example.example_id, rubric_version="v1", score=4)
    store.examples.save((example,))
    store.labels.save((label,))

    assert store.load().examples == (example,)
    assert store.load().labels == (label,)
    assert sorted(path.name for path in (tmp_path / "judge").iterdir()) == [
        "examples.json",
        "labels.json",
    ]


@pytest.mark.parametrize("text", ["{", "{}", '[{"example_id": "x"}]', '[{"score": 9}]'])
def test_an_invalid_file_is_one_error_naming_it(tmp_path: Path, text: str) -> None:
    (tmp_path / "labels.json").write_text(text, encoding="utf-8")

    with pytest.raises(EvalError, match=r"labels\.json") as caught:
        JudgeStore(tmp_path).load()
    assert "\n" not in str(caught.value)


def test_an_example_edited_by_hand_is_refused(tmp_path: Path) -> None:
    store = JudgeStore(tmp_path)
    store.examples.save((_example("Before"),))
    path = tmp_path / "examples.json"
    path.write_text(path.read_text(encoding="utf-8").replace("Before", "After"), encoding="utf-8")

    with pytest.raises(EvalError, match=r"examples\.json"):
        store.load()


def test_a_file_that_cannot_be_written_is_one_error(tmp_path: Path) -> None:
    (tmp_path / "judge").write_text("a file, not a folder", encoding="utf-8")

    with pytest.raises(EvalError, match=r"examples\.json"):
        JudgeStore(tmp_path / "judge").examples.save(())
