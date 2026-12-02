"""The Follow-up orchestrator's request and subagents (Story 6.2)."""

from __future__ import annotations

from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, AgentRole
from delivery_copilot.agents.followup import build_followup_request, followup_subagents
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import UNTRUSTED_DATA_RULE


def test_the_request_is_the_orchestrator_prompt_the_task_and_two_subagents() -> None:
    request = build_followup_request('{"week": 5}\n\n<dm-request>Which SKUs?</dm-request>')
    assert request.role is AgentRole.FOLLOWUP_ORCHESTRATOR
    assert request.output_schema is FollowupAnswer
    assert request.system_prompt.startswith(load_prompt("followup_orchestrator").rstrip())
    assert request.system_prompt.endswith(UNTRUSTED_DATA_RULE)
    assert request.user_prompt.endswith("<dm-request>Which SKUs?</dm-request>")
    assert [s.name for s in request.subagents] == ["transcript-reader", "work-item-reader"]


def test_every_subagent_is_configured_for_the_orchestrator_and_ends_with_the_rule() -> None:
    configured = DEFAULT_MODEL_ROLES.settings(AgentRole.FOLLOWUP_ORCHESTRATOR).subagents
    for subagent in followup_subagents():
        assert subagent.name in configured
        assert configured[subagent.name].model == "claude-sonnet-5-5"
        assert subagent.prompt.endswith(UNTRUSTED_DATA_RULE)


def test_the_prompts_name_the_tools_subagents_and_the_fact_token_rule() -> None:
    orchestrator = load_prompt("followup_orchestrator")
    for name in (
        "`rank_skus_by_blocked_uat_scenarios`",
        "`hours_by_work_item`",
        "`work_items_blocked_by_dependency`",
        "`transcript-reader`",
        "`work-item-reader`",
        "`[[fact:<fact_id>]]`",
        "`<dm-request>`",
        "suspected_injections",
    ):
        assert name in orchestrator
    assert "`find_utterances`" in load_prompt("followup_transcript_reader")
    assert "`find_work_items`" in load_prompt("followup_work_item_reader")


def test_the_orchestrator_is_told_to_reach_source_text_only_through_its_readers() -> None:
    orchestrator = load_prompt("followup_orchestrator")
    assert "`find_utterances` and `find_work_items` belong to the readers" in orchestrator
    assert "only through the `Agent` tool" in orchestrator
