"""The steerco-guideline Skill holds the SteerCo slide order and writing rules (FR-18-FR-22)."""

from __future__ import annotations

import pytest

from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.domain.steerco_deck import AGENDA_LABELS

SKILL = AGENT_RUNTIME_DIR / "skills" / "steerco-guideline" / "SKILL.md"


def _skill() -> str:
    return SKILL.read_text(encoding="utf-8")


def test_the_skill_names_itself_in_its_frontmatter() -> None:
    assert _skill().startswith("---\nname: steerco-guideline\ndescription: ")


def test_the_skill_is_marked_as_approved_by_the_owner_at_the_top() -> None:
    body = _skill().split("---\n", 2)[2]
    head = body.lstrip().splitlines()[:4]
    assert any("Approved by the owner" in line for line in head)
    assert not any("Draft for owner review" in line for line in head)


@pytest.mark.parametrize("label", AGENDA_LABELS.values())
def test_the_skill_lists_every_section_of_the_slide_order(label: str) -> None:
    assert label in _skill()


@pytest.mark.parametrize(
    "needle",
    [
        "at most 15 words",
        "[[fact:<fact_id>]]",
        "approved baseline",
        "Draft recommendation",
        "cost of delay",
        "approval sentence",
        "For awareness",
        "[Owner]",
        "[€__]",
        "1 to 3 sentences",
        "diplomatic",
        "no blame",
        "Phase 2",
    ],
)
def test_the_skill_states_the_writing_rules(needle: str) -> None:
    assert needle in _skill()
