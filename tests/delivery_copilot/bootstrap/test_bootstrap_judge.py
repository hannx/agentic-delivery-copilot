"""The eval judge's key and tracer come from the composition root (AD-11)."""

from __future__ import annotations

import logging
from decimal import Decimal

from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.trace_run import InMemoryTraceSink
from delivery_copilot.bootstrap.judge import (
    build_judge_tracer,
    configure_judge_logging,
    connect_support_verifier,
    judge_api_key,
    support_verifier_settings,
)
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.tracing import TraceEvent, TraceKind


def test_the_key_is_read_from_the_given_environment_only() -> None:
    assert judge_api_key({"MISTRAL_API_KEY": " fake-value \n"}) == "fake-value"
    assert judge_api_key({"MISTRAL_API_KEY": "  "}) is None
    assert judge_api_key({}) is None


def test_the_tracer_redacts_the_key_and_has_no_link_without_langfuse() -> None:
    tracer, link = build_judge_tracer("judge-1", {"MISTRAL_API_KEY": "fake-value-123"})

    tracer.record(TraceEvent(kind=TraceKind.AGENT_CALL, name="x", input="has fake-value-123"))

    assert link is None
    assert isinstance(tracer.sink, InMemoryTraceSink)
    assert tracer.sink.events[0].input == "has [SECRET]"


class _Recorder:
    def record(self, result: CheckResult) -> None:
        raise AssertionError(result.detail)  # pragma: no cover  # nothing is called


def test_the_support_verifier_is_the_one_of_the_runs_under_the_commands_own_cap() -> None:
    session = connect_support_verifier("verifier-1", _Recorder(), Decimal("0.50"), {})

    assert support_verifier_settings().model == "claude-haiku-5-5"
    assert isinstance(session.llm, ClaudeSdkLLM)
    assert session.max_budget_usd == Decimal("0.50")
    assert session.tracer.cost_summary().calls == 0


def test_only_warnings_are_logged_while_the_owner_labels() -> None:
    logger = logging.getLogger("test-judge-logging")

    configure_judge_logging({}, logger)

    assert logger.level == logging.WARNING
    assert logger.handlers
