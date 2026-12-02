"""AC: a fake Weekly-Run-shaped call leaks no pooled name, email, phone or key (FR-43, NFR-6).

The SDK ``query`` is faked; it calls the traced tool the way the CLI would and returns a
result. Prompts, outputs, tool arguments and log lines carry every pooled name, every
company, their emails, a phone number and fake keys. Everything that reaches the trace
events, the (fake) Langfuse client or the log output is checked.
"""

from __future__ import annotations

import asyncio
import functools
import io
import json
import logging
import re
from collections.abc import AsyncIterator, Iterator
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from claude_agent_sdk import (
    ClaudeAgentOptions,
    McpSdkServerConfig,
    Message,
    ResultMessage,
    SdkMcpTool,
    create_sdk_mcp_server,
    tool,
)
from pydantic import BaseModel

from delivery_contracts.model_roles import (
    DEFAULT_MODEL_ROLES,
    AgentRole,
    ModelRoles,
    ModelRoleSettings,
)
from delivery_contracts.name_pools import COMPANY_NAMES, FIRST_NAMES, LAST_NAMES, email_for
from delivery_copilot.adapters import llm_claude_sdk
from delivery_copilot.adapters.trace_langfuse import LangfuseTraceSink
from delivery_copilot.bootstrap import llm as bootstrap_llm
from delivery_copilot.bootstrap.llm import build_llm_port
from delivery_copilot.bootstrap.tracing import build_redactor, build_tracer, install_log_redaction
from delivery_copilot.ports.llm import LLMRequest

# Built at runtime so the secret scanner does not flag these fake values in the repo.
FAKE_ANTHROPIC_KEY = "sk-" + "ant-api03-" + "FAKE0fake1FAKE2fake3"
FAKE_SLACK_TOKEN = "xoxb-" + "0000-1111-FAKEfake"
OPAQUE_SECRET = "opaque-" + "langfuse-secret-value"
PHONE = "+44 20 7946 0958"

PEOPLE = [f"{first} {last}" for first, last in zip(FIRST_NAMES, LAST_NAMES, strict=True)]
EMAILS = [email_for(first, last) for first, last in zip(FIRST_NAMES, LAST_NAMES, strict=True)]
WORDS = (*FIRST_NAMES, *LAST_NAMES, *COMPANY_NAMES)
LITERALS = (*EMAILS, PHONE, FAKE_ANTHROPIC_KEY, FAKE_SLACK_TOKEN, OPAQUE_SECRET)
SENSITIVE_TEXT = " ".join(
    [*PEOPLE, *COMPANY_NAMES, *EMAILS, f"call {PHONE}", FAKE_ANTHROPIC_KEY, FAKE_SLACK_TOKEN]
)

ENV = {
    "ANTHROPIC_API_KEY": "unrelated-anthropic-value",
    "LANGFUSE_PUBLIC_KEY": "pub-fake-value-0001",
    "LANGFUSE_SECRET_KEY": OPAQUE_SECRET,
    "LANGFUSE_HOST": "https://langfuse.invalid",
}


class Summary(BaseModel):
    """The fake analyst's output."""

    text: str


@tool("get_facts", "Return facts.", {"query": str})
# Any: SDK tool handlers take and return untyped JSON-like dicts.
async def get_facts(args: dict[str, Any]) -> dict[str, Any]:
    logging.getLogger("delivery_copilot.tools").info("tool asked about %s", args["query"])
    return {"content": [{"type": "text", "text": f"facts for {args['query']}"}]}


@dataclass
class FakeObservation:
    """A started observation."""

    id: str

    def end(self) -> FakeObservation:
        """End it."""
        return self


@dataclass
class FakeLangfuse:
    """Captures everything the sink would ship; no network."""

    # Any: mirrors the real client's keyword arguments.
    shipped: list[dict[str, Any]] = field(default_factory=list)

    def create_trace_id(self, *, seed: str | None = None) -> str:
        """Return a trace ID."""
        return f"t-{seed}"

    # Any: mirrors the real client's keyword arguments.
    def start_observation(self, **kwargs: Any) -> FakeObservation:
        """Capture the observation."""
        self.shipped.append(kwargs)
        return FakeObservation(id=str(len(self.shipped)))

    def flush(self) -> None:
        """Do nothing."""

    def get_trace_url(self, *, trace_id: str | None = None) -> str | None:
        """Return nothing."""
        return None


class FakeRunQuery:
    """Calls the registered tool like the CLI would, then returns a result."""

    def __init__(self, tools: list[SdkMcpTool[Any]]) -> None:
        """Use the tools registered on the in-process server."""
        self.tools = tools

    async def _stream(self) -> AsyncIterator[Message]:
        for registered in self.tools:
            await registered.handler({"query": SENSITIVE_TEXT})
        yield ResultMessage(
            subtype="success",
            duration_ms=10,
            duration_api_ms=8,
            is_error=False,
            num_turns=2,
            session_id="s-1",
            total_cost_usd=0.042,
            usage={"input_tokens": 1000, "output_tokens": 200},
            structured_output={"text": SENSITIVE_TEXT},
        )

    def __call__(self, *, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
        """Stream the scripted run."""
        return self._stream()


@pytest.fixture
def log_stream() -> Iterator[io.StringIO]:
    stream = io.StringIO()
    handler = logging.StreamHandler(stream)
    handler.setFormatter(
        logging.Formatter(
            "%(levelname)s %(name)s %(message)s %(details)s", defaults={"details": ""}
        )
    )
    package_logger = logging.getLogger("delivery_copilot")
    saved = (package_logger.handlers, package_logger.propagate, package_logger.level)
    package_logger.handlers = [handler]
    package_logger.propagate = False
    package_logger.setLevel(logging.INFO)
    yield stream
    package_logger.handlers, package_logger.propagate, package_logger.level = saved


def _leaks(captured: str) -> list[str]:
    found = [word for word in WORDS if re.search(rf"(?i)\b{re.escape(word)}\b", captured)]
    return found + [literal for literal in LITERALS if literal.lower() in captured.lower()]


def test_fake_run_leaks_nothing_to_traces_or_logs(
    log_stream: io.StringIO, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    registered: list[SdkMcpTool[Any]] = []

    def spy(
        name: str, version: str = "1.0.0", tools: list[SdkMcpTool[Any]] | None = None
    ) -> McpSdkServerConfig:
        registered[:] = tools or []
        return create_sdk_mcp_server(name, version, tools)

    monkeypatch.setattr(llm_claude_sdk, "create_sdk_mcp_server", spy)
    # Bootstrap builds the real adapter; only its SDK entry point is replaced.
    monkeypatch.setattr(
        bootstrap_llm,
        "ClaudeSdkLLM",
        functools.partial(llm_claude_sdk.ClaudeSdkLLM, query=FakeRunQuery(registered)),
    )

    client = FakeLangfuse()
    tracer = build_tracer("run-ac", env=ENV, client_factory=lambda **_: client)
    install_log_redaction(build_redactor(ENV), logging.getLogger("delivery_copilot"))
    # The test toolbox holds only fake tools, so no role keeps a product tool.
    roles = {
        role: settings.model_copy(update={"allowed_tools": (), "subagents": {}})
        for role, settings in DEFAULT_MODEL_ROLES.roles.items()
    }
    roles[AgentRole.RISK_ANALYST] = ModelRoleSettings(
        model="claude-sonnet-5-5", effort="medium", allowed_tools=("get_facts",)
    )
    port = build_llm_port(
        "live", tmp_path, roles=ModelRoles(roles=roles), tools=(get_facts,), tracer=tracer
    )

    run_logger = logging.getLogger("delivery_copilot.application.fake_run")
    run_logger.info(
        "run for %s", SENSITIVE_TEXT, extra={"details": {"people": PEOPLE, "phone": PHONE}}
    )
    request = LLMRequest(
        role=AgentRole.RISK_ANALYST,
        system_prompt=f"You analyse the Program of {COMPANY_NAMES[0]}.",
        user_prompt=SENSITIVE_TEXT,
        output_schema=Summary,
    )
    answer = asyncio.run(port.call(request))
    try:
        raise RuntimeError(SENSITIVE_TEXT)
    except RuntimeError:
        run_logger.exception("analyst failed", extra={"details": FAKE_ANTHROPIC_KEY})
    tracer.flush()

    # The run really carried the sensitive text (the check below is not vacuous).
    assert answer.text == SENSITIVE_TEXT
    assert isinstance(tracer.sink, LangfuseTraceSink)
    sink_events = [event for event in client.shipped if event["name"] != "run run-ac"]
    assert [event["as_type"] for event in sink_events] == ["tool", "generation"]

    logs = log_stream.getvalue()
    traced = json.dumps(client.shipped, default=str) + repr(tracer.cost_summary())
    assert "[PERSON]" in traced
    assert "[PERSON]" in logs
    assert "tool asked about" in logs
    assert "llm call" in logs
    assert _leaks(traced) == []
    assert _leaks(logs) == []
    assert tracer.cost_summary().cost_usd == Decimal("0.042")
