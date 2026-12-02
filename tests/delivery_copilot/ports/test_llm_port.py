"""LLMRequest validates its input and has a stable replay key (AD-14)."""

from __future__ import annotations

import hashlib
import json
from decimal import Decimal

import pytest
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.ports.llm import (
    LLMBudgetExceededError,
    LLMCallError,
    LLMRequest,
    LLMTimeoutError,
    LLMTurnLimitError,
    Subagent,
)


class Answer(BaseModel):
    """A test output schema."""

    text: str


class OtherAnswer(BaseModel):
    """A second schema with the same fields but another title."""

    text: str


def _request(**overrides: object) -> LLMRequest[Answer]:
    values: dict[str, object] = {
        "role": AgentRole.RISK_ANALYST,
        "system_prompt": "You are a test.",
        "user_prompt": "Say hi.",
        "output_schema": Answer,
    }
    values.update(overrides)
    return LLMRequest(**values)  # type: ignore[arg-type]  # values built per test


@pytest.mark.parametrize("prompt", ["", "   \n\t"])
def test_system_prompt_must_not_be_blank(prompt: str) -> None:
    with pytest.raises(ValueError, match="system_prompt"):
        _request(system_prompt=prompt)


@pytest.mark.parametrize("prompt", ["", "  \n"])
def test_user_prompt_must_not_be_blank(prompt: str) -> None:
    with pytest.raises(ValueError, match=r"user_prompt.*risk_analyst"):
        _request(user_prompt=prompt)


def test_key_is_stable_hex_sha256() -> None:
    key = _request().input_key()
    assert key == _request().input_key()
    assert len(key) == 64
    assert int(key, 16) >= 0


@pytest.mark.parametrize(
    "change",
    [
        {"role": AgentRole.SCOPE_ANALYST},
        {"system_prompt": "You are another test."},
        {"user_prompt": "Say bye."},
        {"output_schema": OtherAnswer},
    ],
    ids=["role", "system", "user", "schema"],
)
def test_key_changes_with_every_input_part(change: dict[str, object]) -> None:
    assert _request(**change).input_key() != _request().input_key()


def test_key_does_not_depend_on_schema_dict_order(monkeypatch: pytest.MonkeyPatch) -> None:
    original = Answer.model_json_schema()
    reordered = dict(reversed(list(original.items())))
    assert list(reordered) != list(original)
    key = _request().input_key()
    monkeypatch.setattr(Answer, "model_json_schema", classmethod(lambda cls: reordered))
    assert _request().input_key() == key


def test_request_is_immutable() -> None:
    request = _request()
    with pytest.raises(AttributeError):
        request.user_prompt = "changed"  # type: ignore[misc]  # proving frozen at runtime


# --- spend cap per call and stop errors (Story 3.2) ---


def test_max_budget_is_none_by_default_and_not_part_of_the_replay_key() -> None:
    assert _request().max_budget_usd is None
    capped = _request(max_budget_usd=Decimal("0.4"))
    assert capped.max_budget_usd == Decimal("0.4")
    assert capped.input_key() == _request().input_key()


def test_stop_errors_are_call_errors() -> None:
    for error in (LLMBudgetExceededError, LLMTurnLimitError, LLMTimeoutError):
        assert issubclass(error, LLMCallError)


# --- subagents (Story 6.2) ---

READER = Subagent(
    name="transcript-reader", description="Reads utterances.", prompt="You read utterances."
)


def test_a_request_has_no_subagents_by_default_and_its_key_is_unchanged() -> None:
    request = _request()
    assert request.subagents == ()
    # The key of a request without subagents is the one recorded before Story 6.2.
    schema = Answer.model_json_schema()
    canonical = json.dumps(
        {
            "role": "risk_analyst",
            "system_prompt": "You are a test.",
            "user_prompt": "Say hi.",
            "schema_title": schema["title"],
            "schema": schema,
        },
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
    )
    assert request.input_key() == hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def test_subagents_are_part_of_the_replay_key() -> None:
    plain = _request()
    with_reader = _request(subagents=(READER,))
    other = _request(subagents=(Subagent("transcript-reader", "Reads.", "Other prompt."),))
    assert len({plain.input_key(), with_reader.input_key(), other.input_key()}) == 3


@pytest.mark.parametrize(
    "fields",
    [
        {"name": "Transcript Reader", "description": "d", "prompt": "p"},
        {"name": "reader", "description": " ", "prompt": "p"},
        {"name": "reader", "description": "d", "prompt": ""},
    ],
)
def test_a_subagent_needs_a_plain_name_a_description_and_a_prompt(
    fields: dict[str, str],
) -> None:
    with pytest.raises(ValueError, match="subagent"):
        Subagent(**fields)


def test_two_subagents_may_not_share_a_name() -> None:
    with pytest.raises(ValueError, match="transcript-reader"):
        _request(subagents=(READER, READER))
