"""AC: when the model runtime fails a call, the run shows why, redacted, everywhere (FR-43).

The owner's second real run failed all three analysts within a second and said only
"LLMCallError". Here the product's own bootstrap builds the guarded SDK adapter; only the SDK
``query`` is a fake that answers with an error result, as the CLI does for a rejected key.
Its text holds the run's literal key value (not key-shaped) and a fictional name. The reason
must reach the warning log, the Error Log and the Run Report's missing-analysis notice, with
both redacted.
"""

from __future__ import annotations

import logging
import shutil
from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Final

import pytest
from claude_agent_sdk import ClaudeAgentOptions, ResultMessage
from claude_agent_sdk.types import Message
from mcp import Client

from delivery_contracts.error_log import ErrorType
from delivery_contracts.name_pools import FIRST_NAMES
from delivery_contracts.program_config import SourceConfig
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import run_weekly
from delivery_copilot.domain.redaction import SECRET
from delivery_copilot.ports.source import SourcePort
from mcp_delivery_data.server import create_server

LITERAL_KEY: Final = "plain-literal-test-credential-0042"  # fake, not key-shaped
NAME: Final = FIRST_NAMES[0]
START: Final = datetime(2026, 12, 1, 9, 0, 0, tzinfo=UTC)


class _Clock:
    def __init__(self) -> None:
        self.current = START

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


def _source(config: SourceConfig) -> SourcePort:
    server = create_server()
    return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)


def _rejecting_query(*, prompt: str, options: ClaudeAgentOptions) -> AsyncIterator[Message]:
    async def stream() -> AsyncIterator[Message]:
        yield ResultMessage(
            subtype="success",
            duration_ms=800,
            duration_api_ms=0,
            is_error=True,
            num_turns=0,
            session_id="session",
            result=f"Invalid API key {LITERAL_KEY} (owner {NAME}) · Please run /login",
            api_error_status=401,
        )

    return stream()


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def test_a_rejected_call_shows_its_redacted_reason_in_log_error_log_and_page(
    config_dir: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    defaults: dict[str, Any] = ClaudeSdkLLM.__init__.__kwdefaults__ or {}
    monkeypatch.setitem(defaults, "query", _rejecting_query)
    runs = tmp_path / "runs"

    with caplog.at_level(logging.WARNING):
        started = run_weekly(
            draft_pack=False,
            program_id="PRG-ERP",
            week=5,
            config_dir=config_dir,
            runs_dir=runs,
            env={"ANTHROPIC_API_KEY": LITERAL_KEY},
            source_factory=_source,
            clock=_Clock(),
            tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        )

    reason = "subtype success; API status 401; CLI said: Invalid API key"
    assert started.record.agent_budget is not None
    entries = SqliteState(runs).error_log("PRG-ERP", started.record.run_id)
    failed = [e for e in entries if e.error_type is ErrorType.AGENT_CALL_FAILED]
    assert sorted(e.detail.split(" (", 1)[0] for e in failed) == ["finance", "risk", "scope"]
    page = started.report_path.read_text(encoding="utf-8")
    notices = [part.split("</div>", 1)[0] for part in page.split("Reason reported: ")[1:]]
    warnings = [r.getMessage() for r in caplog.records if "agent step" in r.getMessage()]
    assert len(notices) == len(warnings) == 3
    for text in (*notices, *warnings, *(e.detail for e in failed)):
        assert reason in text
        assert SECRET in text
        assert LITERAL_KEY not in text
        assert NAME not in text
    assert LITERAL_KEY not in page
    assert LITERAL_KEY not in caplog.text
    assert "agent step finance failed: LLMCallError: subtype success" in caplog.text
