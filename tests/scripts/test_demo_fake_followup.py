"""The fake orchestrator of the Follow-up demo answers only with facts code computed."""

from __future__ import annotations

import dataclasses
from typing import Any

import anyio
import pytest
from demo_fake_followup import FakeOrchestrator, FakeOrchestratorError
from pydantic import BaseModel

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.context import UatScenario
from delivery_contracts.facts import FactRegistry
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.model_roles import AgentRole
from delivery_copilot.agents.query_tools import bind_query_session, rank_skus_tool
from delivery_copilot.domain.query_session import QuerySession
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.ports.llm import LLMRequest


class _Other(BaseModel):
    """An output the fake cannot give."""

    text: str


def _request(schema: type[BaseModel]) -> LLMRequest[Any]:
    return LLMRequest(
        role=AgentRole.FOLLOWUP_ORCHESTRATOR,
        system_prompt="s",
        user_prompt="u",
        output_schema=schema,
    )


def _session(*scenarios: UatScenario) -> QuerySession:
    loaded: dict[str, ValidationResult[ContractModel]] = {
        "uat_scenarios": ValidationResult(valid=scenarios, quarantined=()),
        "skus": ValidationResult(valid=(), quarantined=()),
    }
    return QuerySession(
        WeekSnapshot(program_id="PRG-T", week=1, datasets=loaded, gaps=()), FactRegistry()
    )


def _call(orchestrator: FakeOrchestrator, request: LLMRequest[Any], session: QuerySession) -> Any:
    async def run() -> Any:
        with bind_query_session(session):
            return await orchestrator.call(request)

    return anyio.run(run)


def test_with_nothing_blocked_the_answer_says_so_with_the_fact() -> None:
    answer = _call(FakeOrchestrator(), _request(FollowupAnswer), _session())
    [claim] = answer.claims
    assert (
        claim.text
        == "No UAT scenario of the week is blocked: [[fact:uat_blocked_scenarios.program]]."
    )


def test_a_ranking_tool_error_and_an_unknown_schema_are_errors() -> None:
    bare = QuerySession(
        WeekSnapshot(program_id="PRG-T", week=1, datasets={}, gaps=()), FactRegistry()
    )
    with pytest.raises(FakeOrchestratorError, match="ranking tool gave no answer"):
        _call(FakeOrchestrator(), _request(FollowupAnswer), bare)
    with pytest.raises(FakeOrchestratorError, match="_Other"):
        _call(FakeOrchestrator(), _request(_Other), bare)


def test_the_ranking_tool_is_called_from_the_toolbox_given() -> None:
    called: list[Any] = []

    async def spy(args: Any) -> dict[str, Any]:
        called.append(args)
        return await rank_skus_tool.handler(args)

    toolbox = [dataclasses.replace(rank_skus_tool, handler=spy)]
    _call(FakeOrchestrator(tools=toolbox), _request(FollowupAnswer), _session())
    assert called == [{}]
