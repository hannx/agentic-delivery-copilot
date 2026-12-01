"""The RAID rubric's written anchors: one per likelihood and impact value (FR-12)."""

from __future__ import annotations

import pytest

from delivery_copilot.domain.raid_rubric import (
    ANCHORS,
    IMPACT_ANCHORS,
    LIKELIHOOD_ANCHORS,
    RUBRIC_STATUS,
    RubricAnchor,
    anchor_label,
)


@pytest.mark.parametrize(("anchors", "prefix"), [(LIKELIHOOD_ANCHORS, "L"), (IMPACT_ANCHORS, "I")])
def test_one_anchor_per_value_from_one_to_five(
    anchors: tuple[RubricAnchor, ...], prefix: str
) -> None:
    assert [anchor.anchor_id for anchor in anchors] == [f"{prefix}{n}" for n in range(1, 6)]
    assert [anchor.value for anchor in anchors] == list(range(1, 6))


def test_each_anchor_id_gives_its_value() -> None:
    for anchor_id, anchor in ANCHORS.items():
        assert anchor.value == int(anchor_id[1:])
        assert anchor.name.strip()
        assert anchor.text.strip()


def test_impact_anchors_hold_no_figures() -> None:
    for anchor in IMPACT_ANCHORS:
        stripped = anchor.text.replace("impact-2", "").replace("impact-3", "")
        stripped = stripped.replace("impact-4", "").replace("impact-5", "")
        assert not any(character.isdigit() for character in stripped), anchor.anchor_id


def test_anchor_label_is_id_and_name() -> None:
    assert anchor_label("L4") == "L4 Likely"
    assert anchor_label("I5") == "I5 Severe"
    with pytest.raises(KeyError):
        anchor_label("L6")


def test_the_rubric_is_approved_by_the_owner() -> None:
    assert RUBRIC_STATUS == "approved by the owner on 2026-12-01"
