"""The Pack writer drafts the cover message through LLMPort (Story 5.4, FR-21)."""

from __future__ import annotations

from decimal import Decimal

import anyio
import pytest
from pydantic import BaseModel
from sample_pack_draft import sample_cover_message_output, sample_draft, sample_inputs

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import UNTRUSTED_DATA_RULE
from delivery_copilot.application.cover_message_writer import (
    COVER_MESSAGE_PROMPT,
    build_cover_message_request,
    write_cover_message,
)
from delivery_copilot.domain.cover_message import CoverMessage, SubjectStatus
from delivery_copilot.domain.cover_message_inputs import render_cover_message_inputs
from delivery_copilot.ports.llm import LLMCallError

CAP = Decimal("0.40")


def _write(llm: FakeLLM, cap: Decimal | None = CAP) -> CoverMessage:
    draft = sample_draft()

    async def write() -> CoverMessage:
        return await write_cover_message(llm, sample_inputs(), draft, max_budget_usd=cap)

    return anyio.run(write)


def _llm(*outputs: BaseModel | BaseException) -> FakeLLM:
    return FakeLLM({AgentRole.PACK_WRITER: list(outputs)})


def test_the_request_uses_the_role_prompt_rule_cap_and_the_packs_inputs() -> None:
    pack = sample_draft().pack
    request = build_cover_message_request(sample_inputs(), pack, max_budget_usd=CAP)
    assert request.role is AgentRole.PACK_WRITER
    assert COVER_MESSAGE_PROMPT == "cover_message"
    assert request.system_prompt.startswith(load_prompt("cover_message").rstrip())
    assert request.system_prompt.endswith(UNTRUSTED_DATA_RULE)
    assert request.user_prompt == render_cover_message_inputs(sample_inputs(), pack)
    assert request.output_schema is CoverMessageOutput
    assert request.max_budget_usd == CAP


def test_the_cover_message_is_one_call_with_the_given_cap_and_three_bullets_in_order() -> None:
    llm = _llm(sample_cover_message_output())
    message = _write(llm)
    assert len(llm.requests) == 1
    assert llm.requests[0].max_budget_usd == CAP
    assert message.bullets == sample_cover_message_output()
    lines = message.text.splitlines()
    assert lines[3].startswith("- Where we are on plan: Integrations: AMBER; Finance: GREEN;")
    assert lines[4].startswith("- Where we need your help: ")
    assert lines[5].startswith("- For approval at the meeting: ")
    assert message.statuses[1] == SubjectStatus("WS-FIN", "Finance", "GREEN")
    assert message.check.passed


def test_no_cap_is_passed_as_none() -> None:
    llm = _llm(sample_cover_message_output())
    _write(llm, cap=None)
    assert llm.requests[0].max_budget_usd is None


def test_a_failed_call_propagates() -> None:
    with pytest.raises(LLMCallError):
        _write(_llm(LLMCallError("the model call failed")))
