"""Bootstrap builds the redactor, the run tracer and the log filter from an explicit env."""

from __future__ import annotations

import io
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from delivery_copilot.adapters.llm_claude_sdk import CHILD_ENV
from delivery_copilot.adapters.log_redaction import RedactingLogFilter
from delivery_copilot.adapters.trace_file import (
    JsonTraceFileSink,
    read_trace_file,
    trace_file_path,
)
from delivery_copilot.adapters.trace_langfuse import LangfuseTraceSink
from delivery_copilot.adapters.trace_run import InMemoryTraceSink, RunTracer
from delivery_copilot.bootstrap.tracing import (
    SECRET_ENV_NAMES,
    build_redactor,
    build_tracer,
    install_log_redaction,
)
from delivery_copilot.domain.tracing import TraceEvent, TraceKind

FAKE_KEYS = {
    "LANGFUSE_PUBLIC_KEY": "pub-fake-0000-1111",
    "LANGFUSE_SECRET_KEY": "sec-fake-2222-3333",
    "LANGFUSE_HOST": "https://langfuse.invalid",
}


def _env_example_names(repo_root: Path) -> set[str]:
    names = set()
    for line in (repo_root / ".env.example").read_text().splitlines():
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            names.add(stripped.partition("=")[0].strip())
    return names


def test_secret_names_are_every_credential_in_env_example(repo_root: Path) -> None:
    assert set(SECRET_ENV_NAMES) == _env_example_names(repo_root) - {"LANGFUSE_HOST"}


def test_child_process_blanks_every_secret_but_the_anthropic_key() -> None:
    blanked = {name for name, value in CHILD_ENV.items() if value == ""}
    assert blanked >= set(SECRET_ENV_NAMES) - {"ANTHROPIC_API_KEY"}
    assert "ANTHROPIC_API_KEY" not in CHILD_ENV


def test_redactor_redacts_secret_values_from_env() -> None:
    env = {"ANTHROPIC_API_KEY": "opaque-value-without-shape", "OTHER": "visible-value-123"}
    redactor = build_redactor(env)
    assert redactor.redact("k=opaque-value-without-shape v=visible-value-123 Ada") == (
        "k=[SECRET] v=visible-value-123 [PERSON]"
    )


@dataclass
class FakeObservation:
    """A started observation."""

    id: str = "root"

    def end(self) -> FakeObservation:
        """End it."""
        return self


@dataclass
class FakeLangfuse:
    """Records how it was built; no network."""

    # Any: mirrors the real client's keyword arguments.
    kwargs: dict[str, Any] = field(default_factory=dict)

    def create_trace_id(self, *, seed: str | None = None) -> str:
        """Return a trace ID."""
        return f"t-{seed}"

    # Any: mirrors the real client's keyword arguments.
    def start_observation(self, **kwargs: Any) -> FakeObservation:
        """Start an observation."""
        return FakeObservation()

    def flush(self) -> None:
        """Do nothing."""

    def get_trace_url(self, *, trace_id: str | None = None) -> str | None:
        """Return nothing."""
        return None


def test_langfuse_keys_build_a_masked_langfuse_sink() -> None:
    built: list[FakeLangfuse] = []

    # Any: mirrors the real client's keyword arguments.
    def factory(**kwargs: Any) -> FakeLangfuse:
        client = FakeLangfuse(kwargs=kwargs)
        built.append(client)
        return client

    tracer = build_tracer("run-1", env=FAKE_KEYS, client_factory=factory)
    assert isinstance(tracer, RunTracer)
    assert isinstance(tracer.sink, LangfuseTraceSink)
    assert tracer.sink.trace_id == "t-run-1"
    [client] = built
    assert client.kwargs["public_key"] == FAKE_KEYS["LANGFUSE_PUBLIC_KEY"]
    assert client.kwargs["secret_key"] == FAKE_KEYS["LANGFUSE_SECRET_KEY"]
    assert client.kwargs["base_url"] == FAKE_KEYS["LANGFUSE_HOST"]
    mask = client.kwargs["mask"]
    masked = mask(data={"text": "Ada Larkspur used sec-fake-2222-3333", "n": 2})
    assert masked == {"text": "[PERSON] used [SECRET]", "n": 2}


def test_without_host_langfuse_uses_its_default() -> None:
    kwargs: dict[str, Any] = {}

    def factory(**given: Any) -> FakeLangfuse:
        kwargs.update(given)
        return FakeLangfuse()

    env = {k: v for k, v in FAKE_KEYS.items() if k != "LANGFUSE_HOST"}
    build_tracer("run-2", env=env, client_factory=factory)
    assert kwargs["base_url"] is None


@pytest.mark.parametrize("missing", ["LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY"])
def test_missing_key_falls_back_to_memory_with_one_info_log(
    missing: str, caplog: pytest.LogCaptureFixture
) -> None:
    def factory(**kwargs: Any) -> FakeLangfuse:
        pytest.fail("Langfuse must not be built without keys")

    env = {k: v for k, v in FAKE_KEYS.items() if k != missing}
    with caplog.at_level(logging.INFO, logger="delivery_copilot.bootstrap.tracing"):
        tracer = build_tracer("run-3", env=env, client_factory=factory)
    assert isinstance(tracer.sink, InMemoryTraceSink)
    records = [r for r in caplog.records if r.name == "delivery_copilot.bootstrap.tracing"]
    assert len(records) == 1
    assert records[0].levelno == logging.INFO


def test_install_log_redaction_filters_every_handler_once() -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test_bootstrap_tracing.install")
    logger.handlers = [logging.StreamHandler(stream), logging.StreamHandler(io.StringIO())]
    logger.propagate = False
    redactor = build_redactor({})
    installed = install_log_redaction(redactor, logger)
    again = install_log_redaction(redactor, logger)
    assert isinstance(installed, RedactingLogFilter)
    assert again is installed
    for handler in logger.handlers:
        assert [f for f in handler.filters if isinstance(f, RedactingLogFilter)] == [installed]
    logger.warning("Ada here")
    assert stream.getvalue() == "[PERSON] here\n"


def test_install_log_redaction_defaults_to_root_logger() -> None:
    root = logging.getLogger()
    handler = logging.StreamHandler(io.StringIO())
    root.addHandler(handler)
    try:
        installed = install_log_redaction(build_redactor({}))
        assert installed in handler.filters
    finally:
        root.removeHandler(handler)
        for each in root.handlers:
            for existing in [f for f in each.filters if isinstance(f, RedactingLogFilter)]:
                each.removeFilter(existing)


def test_logger_without_handlers_gets_a_filtered_one() -> None:
    logger = logging.getLogger("test_bootstrap_tracing.bare")
    logger.handlers = []
    installed = install_log_redaction(build_redactor({}), logger)
    [handler] = logger.handlers
    assert installed in handler.filters
    logger.handlers = []


class _BrokenTraceId(FakeLangfuse):
    def create_trace_id(self, *, seed: str | None = None) -> str:
        raise RuntimeError("Ada: bad seed")


class _BrokenRoot(FakeLangfuse):
    # Any: mirrors the real client's keyword arguments.
    def start_observation(self, **kwargs: Any) -> FakeObservation:
        raise OSError("Ada: exporter down")


def _broken_factory(**kwargs: Any) -> FakeLangfuse:
    raise ValueError("Ada: bad host")


@pytest.mark.parametrize(
    ("factory", "error_type"),
    [
        (_broken_factory, "ValueError"),
        (lambda **_: _BrokenTraceId(), "RuntimeError"),
        (lambda **_: _BrokenRoot(), "OSError"),
    ],
)
def test_langfuse_failure_falls_back_to_memory_with_a_warning(
    factory: Any, error_type: str, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING, logger="delivery_copilot.bootstrap.tracing"):
        tracer = build_tracer("run-4", env=FAKE_KEYS, client_factory=factory)
    assert isinstance(tracer.sink, InMemoryTraceSink)
    assert error_type in caplog.text
    assert "Ada" not in caplog.text


def test_install_again_with_another_redactor_updates_the_filter() -> None:
    stream = io.StringIO()
    logger = logging.getLogger("test_bootstrap_tracing.reinstall")
    logger.handlers = [logging.StreamHandler(stream)]
    logger.propagate = False
    first = install_log_redaction(build_redactor({}), logger)
    second = install_log_redaction(build_redactor({"SLACK_BOT_TOKEN": "opaque-new-value"}), logger)
    assert second is first
    logger.warning("token opaque-new-value")
    assert stream.getvalue() == "token [SECRET]\n"


def test_build_redactor_adds_extra_names() -> None:
    assert build_redactor({}, extra_names=("Quorbel",)).redact("Quorbel") == "[PERSON]"


def test_without_an_export_dir_there_is_no_export() -> None:
    assert build_tracer("run-5", env={}).export is None


def test_an_export_dir_adds_a_file_export_naming_the_langfuse_trace(tmp_path: Path) -> None:
    def factory(**_: Any) -> FakeLangfuse:
        return FakeLangfuse()

    tracer = build_tracer("run-6", env=FAKE_KEYS, client_factory=factory, export_dir=tmp_path)
    tracer.record(TraceEvent(kind=TraceKind.REVISION, name="claim_revision", input="Ada"))
    tracer.flush()

    assert isinstance(tracer.sink, LangfuseTraceSink)
    assert isinstance(tracer.export, JsonTraceFileSink)
    export = read_trace_file(trace_file_path(tmp_path, "run-6"))
    assert (export.run_id, export.trace_id) == ("run-6", "t-run-6")
    assert [event.input for event in export.events] == ["[PERSON]"]


def test_an_export_without_langfuse_names_no_trace_id(tmp_path: Path) -> None:
    tracer = build_tracer("run-7", env={}, export_dir=tmp_path)
    tracer.flush()

    assert isinstance(tracer.sink, InMemoryTraceSink)
    assert read_trace_file(trace_file_path(tmp_path, "run-7")).trace_id is None
