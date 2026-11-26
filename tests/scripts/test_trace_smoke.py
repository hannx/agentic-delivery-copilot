"""The owner's Langfuse smoke check sends one redacted synthetic trace (no network here)."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

import pytest
from trace_smoke import main


@dataclass
class FakeObservation:
    """A started observation."""

    id: str = "root"

    def end(self) -> FakeObservation:
        """End it."""
        return self


@dataclass
class FakeLangfuse:
    """Captures what would be shipped and how the client was built."""

    # Any: mirrors the real client's keyword arguments.
    built_with: dict[str, Any] = field(default_factory=dict)
    shipped: list[dict[str, Any]] = field(default_factory=list)
    flushes: int = 0

    def create_trace_id(self, *, seed: str | None = None) -> str:
        """Return a trace ID."""
        return "trace-1"

    # Any: mirrors the real client's keyword arguments.
    def start_observation(self, **kwargs: Any) -> FakeObservation:
        """Capture and apply the mask, as the real client does."""
        mask = self.built_with["mask"]
        self.shipped.append({key: mask(data=value) for key, value in kwargs.items()})
        return FakeObservation()

    def flush(self) -> None:
        """Count flushes."""
        self.flushes += 1

    def get_trace_url(self, *, trace_id: str | None = None) -> str | None:
        """Return a fake URL."""
        return f"https://langfuse.invalid/trace/{trace_id}"


ENV = {"LANGFUSE_PUBLIC_KEY": "pub-fake-0000-1111", "LANGFUSE_SECRET_KEY": "sec-fake-2222-3333"}


def test_smoke_sends_a_redacted_trace_and_prints_its_url(
    capsys: pytest.CaptureFixture[str],
) -> None:
    client = FakeLangfuse()

    # Any: mirrors the real client's keyword arguments.
    def factory(**kwargs: Any) -> FakeLangfuse:
        client.built_with = kwargs
        return client

    assert main(env=ENV, client_factory=factory) == 0
    assert capsys.readouterr().out.strip() == "https://langfuse.invalid/trace/trace-1"
    assert client.flushes == 1
    shipped = repr(client.shipped)
    assert "[PERSON]" in shipped
    assert "[SECRET]" in shipped
    assert "[EMAIL]" in shipped
    assert "[COMPANY]" in shipped
    assert "Brightmoor" not in shipped
    assert "Ada" not in shipped
    assert "Larkspur" not in shipped
    assert "sec-fake-2222-3333" not in shipped
    assert "smoke0000fake" not in shipped


def test_smoke_without_keys_fails_with_a_message(capsys: pytest.CaptureFixture[str]) -> None:
    def factory(**kwargs: Any) -> FakeLangfuse:
        pytest.fail("no client without keys")

    assert main(env={}, client_factory=factory) == 1
    assert "LANGFUSE_PUBLIC_KEY" in capsys.readouterr().err


class NoUrlLangfuse(FakeLangfuse):
    """A client that cannot build a trace URL."""

    def get_trace_url(self, *, trace_id: str | None = None) -> str | None:
        """Return no URL."""
        return None


def test_smoke_without_trace_url_fails_with_a_message(capsys: pytest.CaptureFixture[str]) -> None:
    client = NoUrlLangfuse()

    # Any: mirrors the real client's keyword arguments.
    def factory(**kwargs: Any) -> FakeLangfuse:
        client.built_with = kwargs
        return client

    assert main(env=ENV, client_factory=factory) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "trace URL" in captured.err
