"""The Run Report page shows the spend cap, incomplete agent work and the Error Log (Story 3.2)."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.application.run_report import discover_sections
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
RUN_ID = "03-20261201T090000Z"
COST = RunCost(
    calls=2,
    calls_without_cost=0,
    usage=Usage(input_tokens=200, output_tokens=100),
    cost_usd=Decimal("1.2"),
)
HOSTILE = "<script>x</script>"


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(config: ProgramConfig) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=3, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(record=record, snapshot=snapshot, config=config, run_cost=COST)


def _render(inputs: ReportInputs) -> str:
    return HtmlRunReportRenderer().render_run_report(build_run_report(inputs, discover_sections()))


def test_a_run_without_agents_shows_no_spend_cap_or_agent_notice(config: ProgramConfig) -> None:
    html = _render(_inputs(config))
    assert "Spend cap" not in html
    assert "missing analysis" not in html
    assert "No check failed in this run." in html


def test_spend_cap_and_incomplete_agent_work_are_shown(config: ProgramConfig) -> None:
    summary = AgentRunSummary(
        max_budget_usd=Decimal(1),
        cost=COST,
        parts=(
            AgentPartResult("risk", AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED),
            AgentPartResult("scope", AgentRole.SCOPE_ANALYST, AgentPartStatus.NOT_RUN),
        ),
    )
    html = _render(replace(_inputs(config), agents=summary))
    assert "<dt>Spend cap</dt>" in html
    assert "Spend cap USD 1.0000; spent USD 1.2000 in 2 agent calls" in html
    assert html.index("<h2>Data-gap notice</h2>") < html.index(
        "<h2>Data-gap notice: missing analysis</h2>"
    )
    assert (
        "<strong>Scope analysis</strong> (scope, scope_analyst): Not run: the run&#39;s spend cap"
        " was reached" in html
    )


def test_a_failed_parts_reason_is_shown_escaped_on_its_notice(config: ProgramConfig) -> None:
    reason = "API status 401; CLI said: <b>Invalid</b> API key [SECRET]"
    summary = AgentRunSummary(
        max_budget_usd=Decimal(1),
        cost=COST,
        parts=(
            AgentPartResult(
                "finance", AgentRole.FINANCE_ANALYST, AgentPartStatus.FAILED, detail=reason
            ),
        ),
    )
    html = _render(replace(_inputs(config), agents=summary))
    assert (
        "Reason reported: API status 401; CLI said: &lt;b&gt;Invalid&lt;/b&gt; API key [SECRET]"
        in html
    )
    assert "<b>Invalid</b>" not in html


def test_error_log_entries_are_listed_and_escaped(config: ProgramConfig) -> None:
    entry = ErrorLogEntry(
        program_id="PRG-ERP",
        run_id=RUN_ID,
        error_type=ErrorType.TOOL_NOT_ALLOWED,
        found_by="tool_allow_list",
        caught_by=CaughtBy.CHECK,
        detail=f"risk_analyst called {HOSTILE}, which is not on its allow-list",
        recorded_at=NOW,
    )
    html = _render(replace(_inputs(config), error_log=(entry,)))
    assert "<td>tool_not_allowed</td><td>tool_allow_list</td><td>check</td><td>-</td>" in html
    assert HOSTILE not in html
    assert "&lt;script&gt;" in html
