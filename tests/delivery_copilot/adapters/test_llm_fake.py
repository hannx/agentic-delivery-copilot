"""FakeLLM returns canned structured outputs per role, for tests (AD-9)."""

from __future__ import annotations

import asyncio

import pytest
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.llm_fake import FakeLLM, FakeLLMError
from delivery_copilot.ports.llm import LLMError, LLMPort, LLMRequest


class Answer(BaseModel):
    """A test output schema."""

    text: str


class Other(BaseModel):
    """Another schema."""

    value: int


def _request[T: BaseModel](
    schema: type[T], role: AgentRole = AgentRole.RISK_ANALYST
) -> LLMRequest[T]:
    return LLMRequest(role=role, system_prompt="sys", user_prompt="go", output_schema=schema)


def test_returns_canned_outputs_in_order_per_role() -> None:
    fake = FakeLLM(
        {
            AgentRole.RISK_ANALYST: [Answer(text="first"), Answer(text="second")],
            AgentRole.SCOPE_ANALYST: [Answer(text="scope")],
        }
    )
    port: LLMPort = fake

    async def run() -> list[Answer]:
        return [
            await port.call(_request(Answer)),
            await port.call(_request(Answer, AgentRole.SCOPE_ANALYST)),
            await port.call(_request(Answer)),
        ]

    assert [a.text for a in asyncio.run(run())] == ["first", "scope", "second"]
    assert [r.role for r in fake.requests] == [
        AgentRole.RISK_ANALYST,
        AgentRole.SCOPE_ANALYST,
        AgentRole.RISK_ANALYST,
    ]


def test_exhausted_role_raises_naming_role() -> None:
    fake = FakeLLM({AgentRole.RISK_ANALYST: [Answer(text="only")]})
    asyncio.run(fake.call(_request(Answer)))
    with pytest.raises(FakeLLMError, match="risk_analyst"):
        asyncio.run(fake.call(_request(Answer)))


def test_role_without_outputs_raises_naming_role() -> None:
    with pytest.raises(FakeLLMError, match="pack_writer"):
        asyncio.run(FakeLLM({}).call(_request(Answer, AgentRole.PACK_WRITER)))


def test_wrong_canned_type_raises_naming_role() -> None:
    fake = FakeLLM({AgentRole.FINANCE_ANALYST: [Other(value=1)]})
    with pytest.raises(FakeLLMError, match=r"finance_analyst.*Answer"):
        asyncio.run(fake.call(_request(Answer, AgentRole.FINANCE_ANALYST)))


def test_fake_errors_are_llm_errors() -> None:
    assert issubclass(FakeLLMError, LLMError)
