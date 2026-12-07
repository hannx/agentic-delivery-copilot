"""Recorded calls replay by role and input hash, in any order (AD-14, FR-67)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import anyio
import pytest
from claude_agent_sdk import SdkMcpTool, tool
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.llm_recording import (
    CallRecordStore,
    RecordingLLM,
    ReplayLLM,
    journaled_tools,
)
from delivery_copilot.ports.llm import LLMCallError, LLMError, LLMRequest, ReplayMissError


class Answer(BaseModel):
    """A test output schema."""

    text: str


class Other(BaseModel):
    """A schema the recorded response does not fit."""

    value: int


class EchoLLM:
    """Answers each prompt with itself, finishing in reverse order of starting."""

    def __init__(self, count: int) -> None:
        """Expect ``count`` calls."""
        self.count = count
        self.started = 0
        self.start_order: list[str] = []
        self.finish_order: list[str] = []

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Answer after a delay that shrinks with each call started."""
        self.started += 1
        self.start_order.append(request.user_prompt)
        await asyncio.sleep(0.001 * (self.count - self.started))
        self.finish_order.append(request.user_prompt)
        return request.output_schema.model_validate({"text": f"reply to {request.user_prompt}"})


def _request(
    prompt: str, role: AgentRole = AgentRole.RISK_ANALYST, schema: type[BaseModel] = Answer
) -> LLMRequest[BaseModel]:
    return LLMRequest(role=role, system_prompt="sys", user_prompt=prompt, output_schema=schema)


ROLES = [AgentRole.RISK_ANALYST, AgentRole.FINANCE_ANALYST, AgentRole.SCOPE_ANALYST]
REQUESTS = [_request(f"p{i}", ROLES[i % 3]) for i in range(6)]


def test_parallel_record_then_reverse_replay(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    echo = EchoLLM(len(REQUESTS))
    recorder = RecordingLLM(echo, store)

    async def record() -> list[BaseModel]:
        return list(await asyncio.gather(*(recorder.call(r) for r in REQUESTS)))

    recorded = asyncio.run(record())
    assert echo.finish_order != echo.start_order
    assert len(list(tmp_path.glob("*/*.json"))) == len(REQUESTS)

    replay = ReplayLLM(store)

    async def replay_reversed() -> list[BaseModel]:
        return list(await asyncio.gather(*(replay.call(r) for r in reversed(REQUESTS))))

    replayed = list(reversed(asyncio.run(replay_reversed())))
    assert replayed == recorded
    assert [a.model_dump() for a in replayed] == [
        {"text": f"reply to p{i}"} for i in range(len(REQUESTS))
    ]


def test_record_is_one_file_per_call_under_its_role(tmp_path: Path) -> None:
    request = _request("hello", AgentRole.SUPPORT_VERIFIER)
    asyncio.run(RecordingLLM(EchoLLM(1), CallRecordStore(tmp_path)).call(request))
    path = tmp_path / "support_verifier" / f"{request.input_key()}.json"
    record = json.loads(path.read_text())
    assert record["role"] == "support_verifier"
    # Named for what it is: a field called "key" holding a hash reads as a secret to scanners.
    assert record["input_sha256"] == request.input_key()
    assert "key" not in record
    assert record["request"]["schema_title"] == "Answer"
    assert record["response"] == {"text": "reply to hello"}


def test_replay_miss_raises_naming_role_and_key(tmp_path: Path) -> None:
    request = _request("never recorded", AgentRole.SCOPE_ANALYST)
    with pytest.raises(ReplayMissError, match=rf"scope_analyst.*{request.input_key()}") as caught:
        asyncio.run(ReplayLLM(CallRecordStore(tmp_path)).call(request))
    assert caught.value.role is AgentRole.SCOPE_ANALYST


def test_replay_never_falls_back_to_another_role(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    asyncio.run(RecordingLLM(EchoLLM(1), store).call(_request("same")))
    with pytest.raises(ReplayMissError):
        asyncio.run(ReplayLLM(store).call(_request("same", AgentRole.FINANCE_ANALYST)))


def test_replayed_response_must_fit_the_schema(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    request = _request("x")
    asyncio.run(RecordingLLM(EchoLLM(1), store).call(request))
    path = tmp_path / "risk_analyst" / f"{request.input_key()}.json"
    record = json.loads(path.read_text())
    record["response"] = {"text": 5}
    path.write_text(json.dumps(record))
    with pytest.raises(LLMCallError, match="risk_analyst"):
        asyncio.run(ReplayLLM(store).call(request))


def test_failed_inner_call_records_nothing(tmp_path: Path) -> None:
    recorder = RecordingLLM(FakeLLM({}), CallRecordStore(tmp_path))
    with pytest.raises(LLMError):
        asyncio.run(recorder.call(_request("x")))
    assert list(tmp_path.rglob("*.json")) == []


@pytest.mark.parametrize(
    "content",
    ['{"role": "risk_analyst", "resp', '{"role": "risk_analyst"}'],
    ids=["truncated", "no-response"],
)
def test_corrupt_record_raises_naming_role_and_path(content: str, tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    request = _request("x")
    path = store.path(request)
    path.parent.mkdir(parents=True)
    path.write_text(content)
    with pytest.raises(LLMCallError, match=rf"risk_analyst.*{path.name}"):
        asyncio.run(ReplayLLM(store).call(request))


def test_failed_save_leaves_no_temporary_file(tmp_path: Path) -> None:
    class Unserialisable(BaseModel):
        """Dumps to something JSON cannot write."""

        def model_dump(self, **kwargs: object) -> dict[str, object]:
            return {"bad": object()}

    store = CallRecordStore(tmp_path)
    with pytest.raises(TypeError):
        store.save(_request("x"), Unserialisable())
    assert [path for path in tmp_path.rglob("*") if path.is_file()] == []


# --- Tool calls inside a recorded call (Story 7.1) ---

REGISTERED: list[dict[str, Any]] = []
"""What the counting tool was called with, in order: its side effect."""


# Any: SDK tool handlers take and return untyped JSON-like dicts.
@tool("count_facts", "Register a fact; return its ID.", {"name": str})
async def count_facts(args: dict[str, Any]) -> dict[str, Any]:
    REGISTERED.append(args)
    return {"content": [{"type": "text", "text": f"fact-{len(REGISTERED)}"}]}


@pytest.fixture(autouse=True)
def _no_facts_yet() -> None:
    REGISTERED.clear()


class ToolCallingLLM:
    """Answers by calling the tools it was given, as the SDK runs a model's tool calls."""

    def __init__(self, tools: Sequence[SdkMcpTool[Any]], calls: Sequence[dict[str, Any]]) -> None:
        """Call the tool named ``count_facts`` once per argument mapping in ``calls``."""
        self.tools = {sdk_tool.name: sdk_tool for sdk_tool in tools}
        self.calls = calls
        self.count = 0

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Run each tool call in its own task, as the SDK does, then answer."""
        self.count += 1

        async def run(arguments: dict[str, Any]) -> None:
            await self.tools["count_facts"].handler(arguments)

        async with anyio.create_task_group() as group:
            for arguments in self.calls:
                group.start_soon(run, arguments)
        return request.output_schema.model_validate({"text": "done"})


def test_a_recorded_call_keeps_the_tool_calls_made_inside_it(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    inner = ToolCallingLLM(journaled_tools([count_facts]), [{"name": "a"}])
    request = _request("x")
    asyncio.run(RecordingLLM(inner, store).call(request))
    record = json.loads(store.path(request).read_text())
    assert record["tool_calls"] == [
        {"name": "count_facts", "arguments": {"name": "a"}, "is_error": False}
    ]
    assert REGISTERED == [{"name": "a"}]


def test_tool_calls_outside_a_recorded_call_are_not_journaled(tmp_path: Path) -> None:
    [journaled] = journaled_tools([count_facts])

    async def loose() -> None:
        await journaled.handler({"name": "loose"})

    asyncio.run(loose())
    store = CallRecordStore(tmp_path)
    request = _request("x")
    asyncio.run(RecordingLLM(EchoLLM(1), store).call(request))
    assert json.loads(store.path(request).read_text())["tool_calls"] == []


def test_parallel_recorded_calls_keep_their_own_tool_calls(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    tools = journaled_tools([count_facts])
    first, second = _request("first"), _request("second", AgentRole.FINANCE_ANALYST)

    async def both() -> None:
        async with anyio.create_task_group() as group:
            group.start_soon(
                RecordingLLM(ToolCallingLLM(tools, [{"name": "a"}]), store).call, first
            )
            group.start_soon(
                RecordingLLM(ToolCallingLLM(tools, [{"name": "b"}, {"name": "c"}]), store).call,
                second,
            )

    asyncio.run(both())
    assert [c["arguments"] for c in json.loads(store.path(first).read_text())["tool_calls"]] == [
        {"name": "a"}
    ]
    second_calls = json.loads(store.path(second).read_text())["tool_calls"]
    assert sorted(c["arguments"]["name"] for c in second_calls) == ["b", "c"]


def test_replay_runs_the_recorded_tool_calls_again(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    inner = ToolCallingLLM(journaled_tools([count_facts]), [{"name": "a"}, {"name": "b"}])
    request = _request("x")
    asyncio.run(RecordingLLM(inner, store).call(request))
    REGISTERED.clear()
    answer = asyncio.run(ReplayLLM(store, tools=[count_facts]).call(request))
    assert answer == Answer(text="done")
    assert sorted(call["name"] for call in REGISTERED) == ["a", "b"]


def test_a_record_without_tool_calls_still_replays(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    request = _request("old")
    asyncio.run(RecordingLLM(EchoLLM(1), store).call(request))
    path = store.path(request)
    record = json.loads(path.read_text())
    del record["tool_calls"]
    path.write_text(json.dumps(record))
    assert asyncio.run(ReplayLLM(store, tools=[count_facts]).call(request)) == Answer(
        text="reply to old"
    )
    assert REGISTERED == []


def test_replay_of_a_tool_not_in_the_toolbox_fails_naming_it(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    inner = ToolCallingLLM(journaled_tools([count_facts]), [{"name": "a"}])
    request = _request("x")
    asyncio.run(RecordingLLM(inner, store).call(request))
    with pytest.raises(LLMCallError, match="count_facts"):
        asyncio.run(ReplayLLM(store).call(request))


def test_malformed_tool_calls_make_the_record_unreadable(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    request = _request("x")
    asyncio.run(RecordingLLM(EchoLLM(1), store).call(request))
    path = store.path(request)
    record = json.loads(path.read_text())
    record["tool_calls"] = [{"arguments": {}}]
    path.write_text(json.dumps(record))
    with pytest.raises(LLMCallError, match="unreadable"):
        asyncio.run(ReplayLLM(store).call(request))


# --- Reuse before record (Story 7.1) ---


def test_a_call_already_recorded_elsewhere_is_reused_not_paid_for(tmp_path: Path) -> None:
    committed = CallRecordStore(tmp_path / "committed")
    tools = journaled_tools([count_facts])
    request = _request("x")
    asyncio.run(RecordingLLM(ToolCallingLLM(tools, [{"name": "a"}]), committed).call(request))
    REGISTERED.clear()
    inner = ToolCallingLLM(tools, [{"name": "never"}])
    staging, cache = CallRecordStore(tmp_path / "staging"), CallRecordStore(tmp_path / "cache")
    recorder = RecordingLLM(inner, staging, reuse=(committed,), tools=[count_facts], cache=cache)
    assert asyncio.run(recorder.call(request)) == Answer(text="done")
    assert inner.count == 0
    assert REGISTERED == [{"name": "a"}]
    assert json.loads(staging.path(request).read_text()) == json.loads(
        committed.path(request).read_text()
    )


def test_a_paid_call_is_also_kept_in_the_cache(tmp_path: Path) -> None:
    staging, cache = CallRecordStore(tmp_path / "staging"), CallRecordStore(tmp_path / "cache")
    request = _request("x")
    asyncio.run(RecordingLLM(EchoLLM(1), staging, cache=cache).call(request))
    assert cache.path(request).read_text() == staging.path(request).read_text()


def test_the_first_store_holding_a_call_is_reused(tmp_path: Path) -> None:
    first, second = CallRecordStore(tmp_path / "a"), CallRecordStore(tmp_path / "b")
    request = _request("x")
    first.save(request, Answer(text="first"))
    second.save(request, Answer(text="second"))
    recorder = RecordingLLM(EchoLLM(1), CallRecordStore(tmp_path / "s"), reuse=(first, second))
    assert asyncio.run(recorder.call(request)) == Answer(text="first")


# --- a replayed tool call must end as it did when recorded ---

FAIL_ON_REPLAY: list[bool] = []


@tool("flaky_facts", "Register a fact, or fail.", {"name": str})
async def flaky_facts(args: dict[str, Any]) -> dict[str, Any]:
    if FAIL_ON_REPLAY:
        return {"content": [{"type": "text", "text": "no week bound"}], "is_error": True}
    REGISTERED.append(args)
    return {"content": [{"type": "text", "text": "ok"}]}


class FlakyCallingLLM(ToolCallingLLM):
    """Calls ``flaky_facts`` once."""

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Call the tool, then answer."""
        await self.tools["flaky_facts"].handler({"name": "a"})
        return request.output_schema.model_validate({"text": "done"})


def test_a_tool_that_succeeded_when_recorded_and_fails_on_replay_stops_the_call(
    tmp_path: Path,
) -> None:
    store = CallRecordStore(tmp_path)
    request = _request("x")
    asyncio.run(
        RecordingLLM(FlakyCallingLLM(journaled_tools([flaky_facts]), []), store).call(request)
    )
    assert json.loads(store.path(request).read_text())["tool_calls"][0]["is_error"] is False
    FAIL_ON_REPLAY.append(True)
    try:
        with pytest.raises(LLMCallError, match=r"risk_analyst.*flaky_facts"):
            asyncio.run(ReplayLLM(store, tools=[flaky_facts]).call(request))
    finally:
        FAIL_ON_REPLAY.clear()


def test_a_tool_that_failed_when_recorded_is_recorded_as_failed(tmp_path: Path) -> None:
    store = CallRecordStore(tmp_path)
    request = _request("x")
    FAIL_ON_REPLAY.append(True)
    try:
        asyncio.run(
            RecordingLLM(FlakyCallingLLM(journaled_tools([flaky_facts]), []), store).call(request)
        )
        assert json.loads(store.path(request).read_text())["tool_calls"][0]["is_error"] is True
        assert asyncio.run(ReplayLLM(store, tools=[flaky_facts]).call(request)) == Answer(
            text="done"
        )
    finally:
        FAIL_ON_REPLAY.clear()


def test_an_old_tool_call_without_its_outcome_replays_whatever_the_outcome(
    tmp_path: Path,
) -> None:
    store = CallRecordStore(tmp_path)
    request = _request("x")
    asyncio.run(
        RecordingLLM(FlakyCallingLLM(journaled_tools([flaky_facts]), []), store).call(request)
    )
    path = store.path(request)
    record = json.loads(path.read_text())
    del record["tool_calls"][0]["is_error"]
    path.write_text(json.dumps(record))
    FAIL_ON_REPLAY.append(True)
    try:
        assert asyncio.run(ReplayLLM(store, tools=[flaky_facts]).call(request)) == Answer(
            text="done"
        )
    finally:
        FAIL_ON_REPLAY.clear()
