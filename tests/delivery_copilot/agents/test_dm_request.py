"""Every analyst request carries the DM's request in markers, with the prompt rule (FR-9)."""

from __future__ import annotations

from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.agents.dm_request import DM_REQUEST_RULE, with_dm_request
from delivery_copilot.domain.dm_request import DM_REQUEST_CLOSE, DM_REQUEST_OPEN
from delivery_copilot.ports.llm import LLMRequest


class Answer(BaseModel):
    """A test output schema."""

    text: str


REQUEST = LLMRequest(
    role=AgentRole.SCOPE_ANALYST,
    system_prompt="You are the Scope Analyst.\n",
    user_prompt='{"week": 5}\n',
    output_schema=Answer,
)


def test_without_a_request_the_llm_request_is_unchanged() -> None:
    assert with_dm_request(REQUEST, None) is REQUEST


def test_the_request_ends_the_user_prompt_and_the_rule_ends_the_system_prompt() -> None:
    changed = with_dm_request(REQUEST, "Focus on cutover")
    assert changed.user_prompt == '{"week": 5}\n\n<dm-request>Focus on cutover</dm-request>'
    assert changed.system_prompt == f"You are the Scope Analyst.\n\n{DM_REQUEST_RULE}"
    assert (changed.role, changed.output_schema) == (REQUEST.role, REQUEST.output_schema)


def test_the_rule_names_the_markers_and_the_answers_request_flag() -> None:
    assert DM_REQUEST_OPEN in DM_REQUEST_RULE
    assert DM_REQUEST_CLOSE in DM_REQUEST_RULE
    assert "answers_request" in DM_REQUEST_RULE
