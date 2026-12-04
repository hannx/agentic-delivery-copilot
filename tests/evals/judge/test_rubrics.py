"""The judge's rubrics: draft text, five described scores, a version that ignores the status."""

from __future__ import annotations

from pathlib import Path

import pytest

from evals.errors import EvalError
from evals.judge.rubrics import (
    DEFAULT_RUBRICS_DIR,
    RubricId,
    RubricStatus,
    load_rubric,
    load_rubrics,
)

TEXT = "# Claim support\n\nStatus: {status}\n\nDoes it?\n\n- 5: yes\n"


def _write(folder: Path, status: str, text: str = TEXT) -> None:
    (folder / "claim_support.md").write_text(text.replace("{status}", status), encoding="utf-8")


def test_every_committed_rubric_describes_each_score_and_is_a_known_status() -> None:
    rubrics = load_rubrics(DEFAULT_RUBRICS_DIR)

    assert set(rubrics) == set(RubricId)
    for rubric in rubrics.values():
        assert rubric.title
        for score in range(1, 6):
            assert f"\n- {score}: " in rubric.text
        assert "Status:" not in rubric.text


def test_approving_a_rubric_keeps_its_version(tmp_path: Path) -> None:
    _write(tmp_path, "Draft for owner review")
    draft = load_rubric(RubricId.CLAIM_SUPPORT, tmp_path)
    _write(tmp_path, "Approved by owner")
    approved = load_rubric(RubricId.CLAIM_SUPPORT, tmp_path)

    assert (draft.status, approved.status) == (RubricStatus.DRAFT, RubricStatus.APPROVED)
    assert draft.version == approved.version
    assert draft.title == "Claim support"


def test_changing_the_text_changes_the_version(tmp_path: Path) -> None:
    _write(tmp_path, "Draft for owner review")
    before = load_rubric(RubricId.CLAIM_SUPPORT, tmp_path).version
    _write(tmp_path, "Draft for owner review", TEXT.replace("yes", "fully"))

    assert load_rubric(RubricId.CLAIM_SUPPORT, tmp_path).version != before


@pytest.mark.parametrize("status", ["Aproved", "Draft for owner review\nStatus: Approved by owner"])
def test_a_rubric_without_one_known_status_line_names_the_file(tmp_path: Path, status: str) -> None:
    _write(tmp_path, status)

    with pytest.raises(EvalError, match=r"claim_support\.md"):
        load_rubric(RubricId.CLAIM_SUPPORT, tmp_path)


def test_a_missing_rubric_names_the_file(tmp_path: Path) -> None:
    with pytest.raises(EvalError, match=r"claim_support\.md"):
        load_rubric(RubricId.CLAIM_SUPPORT, tmp_path)
