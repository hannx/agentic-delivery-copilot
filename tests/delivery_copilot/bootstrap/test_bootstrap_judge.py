"""The eval judge's key and tracer come from the composition root (AD-11)."""

from __future__ import annotations

import logging

from delivery_copilot.adapters.trace_run import InMemoryTraceSink
from delivery_copilot.bootstrap.judge import (
    build_judge_tracer,
    configure_judge_logging,
    judge_api_key,
)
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


def test_only_warnings_are_logged_while_the_owner_labels() -> None:
    logger = logging.getLogger("test-judge-logging")

    configure_judge_logging({}, logger)

    assert logger.level == logging.WARNING
    assert logger.handlers
