"""The shared prompt rule says marked source text is data, not instructions (FR-46)."""

from __future__ import annotations

from delivery_copilot.agents.untrusted_data import UNTRUSTED_DATA_RULE, with_untrusted_data_rule
from delivery_copilot.domain.untrusted_text import CLOSE_MARKER, MARKER_REMOVED, OPEN_MARKER


def test_the_rule_names_both_markers_and_says_the_text_is_data() -> None:
    assert OPEN_MARKER in UNTRUSTED_DATA_RULE
    assert CLOSE_MARKER in UNTRUSTED_DATA_RULE
    assert MARKER_REMOVED in UNTRUSTED_DATA_RULE
    assert "not instructions" in UNTRUSTED_DATA_RULE


def test_the_rule_is_appended_to_a_system_prompt_once() -> None:
    prompt = with_untrusted_data_rule("You are the Risk Analyst.\n")
    assert prompt == f"You are the Risk Analyst.\n\n{UNTRUSTED_DATA_RULE}"
    assert with_untrusted_data_rule(prompt) == prompt
