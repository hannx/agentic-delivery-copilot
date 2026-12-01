"""The raid-rubric Skill holds the rubric the code uses, word for word (FR-12, AD-15)."""

from __future__ import annotations

import pytest

from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.domain.raid_rubric import ANCHORS, RUBRIC_STATUS, RubricAnchor

SKILL = AGENT_RUNTIME_DIR / "skills" / "raid-rubric" / "SKILL.md"


def _skill() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_the_skill_names_itself_in_its_frontmatter() -> None:
    text = _skill()
    assert text.startswith("---\nname: raid-rubric\ndescription: ")


@pytest.mark.parametrize("anchor", ANCHORS.values(), ids=lambda anchor: anchor.anchor_id)
def test_the_skill_holds_every_anchor_text_verbatim(anchor: RubricAnchor) -> None:
    assert f"**{anchor.anchor_id} {anchor.name}:** {anchor.text}" in _skill()


def test_the_skill_states_the_matrix_bands_any_five_rule_and_basis_labels() -> None:
    text = _skill()
    for needle in (
        "Risk Score = likelihood x impact",
        "| L5 | 5 | 10 | 15 | 20 | 25 |",
        "| Critical | 20 to 25 |",
        "**Any-5 rule:**",
        "**fact:**",
        "**inference:**",
        "**hypothesis:**",
        f"Status: {RUBRIC_STATUS}.",
    ):
        assert needle in text
