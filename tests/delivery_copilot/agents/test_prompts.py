"""System prompts are versioned files read as they are (AD-15)."""

from __future__ import annotations

import pytest

from delivery_copilot.agents.prompts import PROMPTS_DIR, PromptNotFoundError, load_prompt
from delivery_copilot.domain.client_safe import INTERNAL_ACRONYMS, INTERNAL_TERMS


def test_the_risk_analyst_prompt_is_its_files_text() -> None:
    assert load_prompt("risk_analyst") == (PROMPTS_DIR / "risk_analyst.md").read_text(
        encoding="utf-8"
    )


def test_the_risk_analyst_prompt_points_to_the_untrusted_data_rule_and_names_its_skill() -> None:
    prompt = load_prompt("risk_analyst")
    assert "is marked as untrusted data (see the rule at the end of this prompt)" in prompt
    assert "one JSON document" in prompt
    assert "`raid-rubric` Skill" in prompt
    assert "suspected_injections" in prompt


@pytest.mark.parametrize("name", ["missing", "../risk_analyst", "Risk", ""])
def test_an_unknown_or_bad_name_is_refused(name: str) -> None:
    with pytest.raises(PromptNotFoundError):
        load_prompt(name)


def test_the_finance_analyst_prompt_names_its_tool_and_the_fact_token_rule() -> None:
    prompt = load_prompt("finance_analyst")
    assert prompt == (PROMPTS_DIR / "finance_analyst.md").read_text(encoding="utf-8")
    assert "`[[fact:<fact_id>]]`" in prompt
    assert "`hours_by_work_item`" in prompt
    assert "one JSON document" in prompt
    assert "category 7 Signal" in prompt
    assert "suspected_injections" in prompt


def test_the_scope_analyst_prompt_points_to_the_untrusted_data_rule_and_its_outputs() -> None:
    prompt = load_prompt("scope_analyst")
    assert prompt == (PROMPTS_DIR / "scope_analyst.md").read_text(encoding="utf-8")
    assert "is marked as untrusted data (see the rule at the end of this prompt)" in prompt
    assert "one JSON document" in prompt
    for name in ("cr_candidates", "reopened_judgements", "suspected_injections"):
        assert name in prompt
    assert "CR Candidate" in prompt


def test_the_pack_writer_prompt_names_its_skill_parts_and_rules() -> None:
    prompt = load_prompt("pack_writer")
    assert prompt == (PROMPTS_DIR / "pack_writer.md").read_text(encoding="utf-8")
    assert "`steerco-guideline` Skill" in prompt
    assert "is marked as untrusted data (see the rule at the end of this prompt)" in prompt
    assert "one JSON document" in prompt
    assert "`[[fact:<fact_id>]]`" in prompt
    for part in ('"part": "core"', '"part": "rest"'):
        assert part in prompt
    assert "[Owner]" in prompt


def test_the_cover_message_prompt_names_its_bullets_and_rules() -> None:
    prompt = load_prompt("cover_message")
    assert prompt == (PROMPTS_DIR / "cover_message.md").read_text(encoding="utf-8")
    assert "is marked as untrusted data (see the rule at the end of this prompt)" in prompt
    assert "one JSON document" in prompt
    assert "`[[fact:<fact_id>]]`" in prompt
    assert "`steerco-guideline` Skill" in prompt
    for bullet in ("`on_plan`", "`business_help`", "`approvals`"):
        assert bullet in prompt
    assert "Never write a RAG Status" in prompt


def test_the_pack_revision_rule_lists_every_internal_term() -> None:
    prompt = load_prompt("pack_revision")
    for term in (*INTERNAL_TERMS, *INTERNAL_ACRONYMS):
        assert term in prompt or term in {"utilization", "contingencies"}, term
    assert "`notes.decision_detail[i][n]` is sentence `n` of `notes.decision_details[i]`" in prompt


def test_the_pack_writer_prompt_states_the_client_safe_rule() -> None:
    prompt = load_prompt("pack_writer")
    assert "never mention margin, the rate card" in prompt
    assert "(CV, CPI, EAC, ETC, VAC, TCPI)" in prompt


def test_the_pack_editor_prompt_names_its_inputs_outputs_and_rules() -> None:
    prompt = load_prompt("pack_editor")
    assert prompt == (PROMPTS_DIR / "pack_editor.md").read_text(encoding="utf-8")
    assert "is marked as untrusted data (see the rule at the end of this prompt)" in prompt
    assert "`<dm-request>`" in prompt
    assert "`[[fact:<fact_id>]]`" in prompt
    for name in ("`changes`", "`summary`", "`blocks`", "`facts`", "`location`", "`new_text`"):
        assert name in prompt
    assert "`notes.decision_detail[i][n]`" in prompt
    for term in (*INTERNAL_TERMS, *INTERNAL_ACRONYMS):
        assert term in prompt or term in {"utilization", "contingencies"}, term
