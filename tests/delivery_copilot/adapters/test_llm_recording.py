"""Recorded calls replay by role and input hash, in any order (AD-14, FR-67)."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.llm_recording import CallRecordStore, RecordingLLM, ReplayLLM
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
    assert record["key"] == request.input_key()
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
    assert list(tmp_path.rglob("*")) == [tmp_path / "risk_analyst"]
