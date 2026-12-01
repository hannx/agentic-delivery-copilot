"""Loading a seed's answer key with its optional, reasoned additions."""

from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any

import pytest

from evals.answer_key_store import DEFAULT_ANSWER_KEYS_DIR, load_answer_key
from evals.errors import AnswerKeyError


def _signal(work_item_id: str = "INT-999", detection_week: int = 3) -> dict[str, Any]:
    return {
        "category": 5,
        "anchors": {"work_item_ids": [work_item_id]},
        "level": "High",
        "detection_week": detection_week,
        "description": "A legitimate finding the key missed",
    }


def _addition(
    reason: str = "Owner review: the slip on INT-999 is real",
    first: int = 3,
    last: int = 5,
    signal: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "reason": reason,
        "weeks": {"first": first, "last": last},
        "signal": signal or _signal(),
    }


@pytest.fixture
def seed_dir(tmp_path: Path) -> Path:
    folder = tmp_path / "42"
    folder.mkdir()
    shutil.copy(DEFAULT_ANSWER_KEYS_DIR / "42" / "answer_key.json", folder / "answer_key.json")
    return folder


def _write_additions(seed_dir: Path, additions: list[dict[str, Any]]) -> Path:
    path = seed_dir / "additions.json"
    path.write_text(json.dumps({"additions": additions}), encoding="utf-8")
    return path


def test_loads_the_committed_dev_key_without_additions() -> None:
    loaded = load_answer_key(DEFAULT_ANSWER_KEYS_DIR / "42")

    assert loaded.key.program_id == "PRG-ERP"
    assert len(loaded.key.storylines) == 6
    assert [weekly.week for weekly in loaded.key.weeks] == list(range(1, 11))
    assert loaded.additions == ()


def test_additions_are_merged_into_their_weeks_only(seed_dir: Path) -> None:
    before = load_answer_key(seed_dir).key
    _write_additions(seed_dir, [_addition()])

    loaded = load_answer_key(seed_dir)

    counts = {w.week: len(w.signals) for w in loaded.key.weeks}
    before_counts = {w.week: len(w.signals) for w in before.weeks}
    assert {week: counts[week] - before_counts[week] for week in counts} == {
        week: 1 if 3 <= week <= 5 else 0 for week in range(1, 11)
    }
    assert loaded.key.weeks[2].signals[-1].anchors.work_item_ids == ("INT-999",)
    assert [addition.reason for addition in loaded.additions] == [
        "Owner review: the slip on INT-999 is real"
    ]


@pytest.mark.parametrize(
    ("addition", "message"),
    [
        (_addition(reason="   "), "reason"),
        (_addition(first=5, last=3), "first week must not be after the last"),
        (_addition(first=9, last=11), "week 11 is not in the answer key"),
        (_addition(signal=_signal(detection_week=4)), "detection week"),
        (_addition(signal={**_signal(), "storyline_id": "SL-99"}), "storyline"),
    ],
)
def test_a_bad_addition_names_the_file(
    seed_dir: Path, addition: dict[str, Any], message: str
) -> None:
    path = _write_additions(seed_dir, [addition])

    with pytest.raises(AnswerKeyError, match=message) as raised:
        load_answer_key(seed_dir)
    assert str(path) in str(raised.value)


def test_a_missing_or_broken_key_is_an_answer_key_error(tmp_path: Path) -> None:
    with pytest.raises(AnswerKeyError, match="cannot be read"):
        load_answer_key(tmp_path)
    (tmp_path / "answer_key.json").write_text("{", encoding="utf-8")
    with pytest.raises(AnswerKeyError, match=r"answer_key\.json"):
        load_answer_key(tmp_path)


def test_broken_additions_json_is_an_answer_key_error(seed_dir: Path) -> None:
    (seed_dir / "additions.json").write_text("[", encoding="utf-8")

    with pytest.raises(AnswerKeyError, match=r"additions\.json"):
        load_answer_key(seed_dir)
