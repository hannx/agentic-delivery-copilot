"""FakeLLM returns canned structured outputs per role, for tests (AD-9)."""

from __future__ import annotations

import asyncio
from dataclasses import replace
from decimal import Decimal

import pytest
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.llm_fake import FakeLLM, FakeLLMError
from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer
from delivery_copilot.domain.redaction import Redactor
from delivery_copilot.domain.tracing import TraceKind, Usage
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMError,
    LLMPort,
    LLMRequest,
    LLMTurnLimitError,
)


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


# --- canned failures and traced cost (Story 3.2) ---


def test_a_canned_exception_is_raised_in_its_turn() -> None:
    stop = LLMBudgetExceededError("role risk_analyst: budget")
    fake = FakeLLM({AgentRole.RISK_ANALYST: [stop, Answer(text="after")]})
    with pytest.raises(LLMBudgetExceededError):
        asyncio.run(fake.call(_request(Answer)))
    assert asyncio.run(fake.call(_request(Answer))) == Answer(text="after")


def test_without_a_tracer_nothing_is_traced() -> None:
    fake = FakeLLM({AgentRole.RISK_ANALYST: [Answer(text="a")]}, cost_usd=Decimal("0.6"))
    asyncio.run(fake.call(_request(Answer)))
    assert fake.tracer is None


def test_with_a_tracer_every_call_records_an_agent_call_with_usage_and_cost() -> None:
    sink = InMemoryTraceSink()
    tracer = RunTracer(sink, Redactor.from_name_pools())
    usage = Usage(input_tokens=100, output_tokens=20)
    stop = LLMTurnLimitError("role risk_analyst: turns")
    fake = FakeLLM(
        {AgentRole.RISK_ANALYST: [Answer(text="a"), stop]},
        tracer=tracer,
        usage=usage,
        cost_usd=Decimal("0.6"),
    )
    asyncio.run(fake.call(_request(Answer)))
    with pytest.raises(LLMTurnLimitError):
        asyncio.run(fake.call(_request(Answer)))
    first, second = sink.events
    assert (first.kind, first.role, first.usage, first.cost_usd) == (
        TraceKind.AGENT_CALL,
        "risk_analyst",
        usage,
        Decimal("0.6"),
    )
    assert not first.is_error
    assert first.output == {"text": "a"}
    assert second.is_error
    assert second.error == "LLMTurnLimitError"
    assert tracer.cost_summary().cost_usd == Decimal("1.2")


def test_a_traced_call_carries_its_budget() -> None:
    sink = InMemoryTraceSink()
    fake = FakeLLM(
        {AgentRole.RISK_ANALYST: [Answer(text="a")]},
        tracer=RunTracer(sink, Redactor.from_name_pools()),
    )
    asyncio.run(fake.call(replace(_request(Answer), max_budget_usd=Decimal("0.05"))))
    assert sink.events[0].budget_usd == Decimal("0.05")


def test_an_exhausted_role_is_not_traced() -> None:
    sink = InMemoryTraceSink()
    fake = FakeLLM({}, tracer=RunTracer(sink, Redactor.from_name_pools()))
    with pytest.raises(FakeLLMError):
        asyncio.run(fake.call(_request(Answer)))
    assert sink.events == []
