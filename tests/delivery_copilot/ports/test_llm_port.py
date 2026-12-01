"""LLMRequest validates its input and has a stable replay key (AD-14)."""

from __future__ import annotations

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
