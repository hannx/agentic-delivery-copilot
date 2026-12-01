"""A failed SDK call says why: subtype, the CLI's error text and exit code, redacted (FR-43).

The owner's second real run failed every analyst within a second with only
"LLMCallError". These tests give the adapter fake SDK failures that carry the CLI's reason
and check that the reason reaches ``LLMError.detail`` and the message, with key-shaped
strings and fictional names redacted and long text cut.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Sequence
from typing import Any, Final

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    CLIConnectionError,
    CLINotFoundError,
    ProcessError,
    ResultError,
    ResultMessage,
)
from claude_agent_sdk.types import Message
from pydantic import BaseModel

from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, AgentRole
from delivery_contracts.name_pools import FIRST_NAMES
from delivery_copilot.adapters.llm_claude_sdk import MAX_DETAIL_CHARS, ClaudeSdkLLM
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.domain.redaction import SECRET, Redactor
from delivery_copilot.ports.llm import LLMCallError, LLMRequest

KEY_SHAPED: Final = "sk-ant-api03-abcdefghijklmnop"  # a fake, key-shaped string
NAME: Final = FIRST_NAMES[0]


class Answer(BaseModel):
    """Any output schema; no call in these tests succeeds."""

    ok: bool


class _Failing:
    """Stands in for the SDK ``query``: yields ``messages``, then raises ``error`` if any."""

    def __init__(self, messages: Sequence[Message] = (), error: Exception | None = None) -> None:
        self.messages = messages
        self.error = error

    async def _stream(self) -> AsyncIterator[Message]:
        for message in self.messages:
            yield message
        if self.error is not None:
            raise self.error

    def __call__(self, *, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        return self._stream()


def _error_result(**overrides: Any) -> ResultMessage:
    values: dict[str, Any] = {
        "subtype": "success",
        "duration_ms": 900,
        "duration_api_ms": 0,
        "is_error": True,
        "num_turns": 0,
        "session_id": "session",
        "result": f"Invalid API key {KEY_SHAPED} for {NAME} · Please run /login",
        "api_error_status": 401,
    }
    values.update(overrides)
    return ResultMessage(**values)


def _fail(query: _Failing) -> LLMCallError:
    adapter = ClaudeSdkLLM(
        DEFAULT_MODEL_ROLES,
        AGENT_RUNTIME_DIR,
        tools=PRODUCT_TOOLS,
        query=query,
        redactor=Redactor.from_name_pools(),
    )
    request = LLMRequest(
        role=AgentRole.FINANCE_ANALYST, system_prompt="s", user_prompt="u", output_schema=Answer
    )
    with pytest.raises(LLMCallError) as caught:
        asyncio.run(adapter.call(request))
    return caught.value


def _assert_redacted(text: str) -> None:
    assert KEY_SHAPED not in text
    assert NAME not in text
    assert SECRET in text


def test_an_error_result_names_its_subtype_status_and_the_clis_text_redacted() -> None:
    error = _fail(_Failing([_error_result()]))

    assert error.detail is not None
    for needle in ("subtype success", "API status 401", "Invalid API key", "Please run /login"):
        assert needle in error.detail
    _assert_redacted(error.detail)
    assert error.detail in str(error)


def test_a_result_error_raised_by_the_sdk_carries_its_text_errors_and_exit_code() -> None:
    raised = ResultError(
        "Claude Code returned an error result",
        data={
            "subtype": "error_during_execution",
            "result": f"Credit balance is too low for key {KEY_SHAPED}",
            "errors": ["billing_error"],
            "api_error_status": 400,
        },
        exit_code=1,
    )

    error = _fail(_Failing(error=raised))

    assert error.detail is not None
    for needle in (
        "subtype error_during_execution",
        "API status 400",
        "Credit balance is too low",
        "billing_error",
        "exit code 1",
    ):
        assert needle in error.detail
    _assert_redacted(error.detail)


def test_a_process_error_carries_its_exit_code_and_stderr_redacted() -> None:
    raised = ProcessError("Command failed", exit_code=1, stderr=f"auth failed for {KEY_SHAPED}")

    error = _fail(_Failing(error=raised))

    assert error.detail is not None
    assert "exit code 1" in error.detail
    assert "auth failed" in error.detail
    _assert_redacted(error.detail)


def test_long_text_is_cut_and_whitespace_collapsed() -> None:
    error = _fail(_Failing([_error_result(result="word\n\n  " * 500)]))

    assert error.detail is not None
    assert len(error.detail) <= MAX_DETAIL_CHARS
    assert error.detail.endswith("\N{HORIZONTAL ELLIPSIS}")
    assert "\n" not in error.detail
    assert "  " not in error.detail


def test_a_missing_cli_is_named_without_its_path() -> None:
    error = _fail(_Failing(error=CLINotFoundError(cli_path="/Users/someone/bin/claude")))

    assert error.detail == "the Claude Code CLI was not found"


def test_any_other_sdk_error_gives_its_type_and_text_with_home_folders_hidden() -> None:
    raised = CLIConnectionError("Working directory does not exist: /Users/someone/runtime")

    error = _fail(_Failing([_error_result(result="Overloaded")], error=raised))

    assert error.detail is not None
    assert error.detail.startswith("subtype success; API status 401; CLI said: Overloaded")
    assert "CLIConnectionError: Working directory does not exist: ~/runtime" in error.detail
    assert "someone" not in error.detail
