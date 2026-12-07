"""AC (Story 3.9): the verification gate catches the Tax API misattribution in a real run.

The Weekly Run reads seed 42 week 7 through the real MCP source in process. In the
Integrations meeting TR-07-3, the Integration Architect (P-018) says "If the Tax API gateway
isn't up by Wednesday, we're stuck." (U06); the Process Owner (P-002) speaks just before in
similar words. The fake Risk Analyst attributes the sentence to P-002. The gate must send the
Claim back, log each failed attempt, and either put the fixed Claim in place or show it as
unverified with the reason, in its section and in the Verification gate section.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from fake_support_verifier import ALL_SUPPORTED
from mcp import Client
from pydantic import BaseModel

from delivery_contracts.claim_revision import ClaimRevisionOutput, RevisedClaim
from delivery_contracts.error_log import ErrorLogEntry, ErrorType
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.signals import UtteranceCitation
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.verification_gate import RECHECK_EVENT, REVISION_EVENT
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import run_weekly
from delivery_copilot.domain.tracing import RunCost, TraceEvent, Usage
from delivery_copilot.ports.llm import LLMPort
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.trace import TracePort
from mcp_delivery_data.server import create_server

WEEK = 7
START = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
TAX_QUOTE = "If the Tax API gateway isn't up by Wednesday, we're stuck."
U06 = "TR-07-3-U06"
OWNER, ARCHITECT = "P-002", "P-018"
LOCATION = "raid_entries[0].description"
NOT_VERIFIED = "Not yet verified: the verification gate is not built yet (Story 3.9)."


def _said(speaker_id: str) -> dict[str, str]:
    return {"kind": "utterance", "utterance_id": U06, "speaker_id": speaker_id}


RISK = RiskAnalystOutput.model_validate(
    {
        "raid_entries": [
            {
                "raid_type": "Risk",
                "description": {
                    "text": f'The Process Owner warned "{TAX_QUOTE}"',
                    "basis": "fact",
                    "citations": [_said(OWNER)],
                },
                "anchors": {"utterance_ids": [U06]},
                "likelihood": {
                    "low": 3,
                    "anchors": ["L3"],
                    "reason": {"text": "The gateway is not up yet", "basis": "inference"},
                },
                "impact": {
                    "low": 3,
                    "anchors": ["I3"],
                    "reason": {"text": "E-invoice signing waits on it", "basis": "inference"},
                },
            }
        ]
    }
)


def _revision(speaker_id: str, role: str) -> ClaimRevisionOutput:
    return ClaimRevisionOutput(
        claims=(
            RevisedClaim(
                location=LOCATION,
                text=f'The {role} warned "{TAX_QUOTE}"',
                citations=(UtteranceCitation(utterance_id=U06, speaker_id=speaker_id),),
            ),
        )
    )


class _Clock:
    def __init__(self) -> None:
        self.ticks = 0

    def now(self) -> datetime:
        self.ticks += 1
        return START.replace(second=self.ticks % 60)


@dataclass
class _KeptTracer:
    """The run's real tracer, keeping every event it records for the test to read."""

    inner: TracePort
    events: list[TraceEvent] = field(default_factory=list)

    def record(self, event: TraceEvent) -> None:
        self.events.append(event)
        self.inner.record(event)

    def cost_summary(self) -> RunCost:
        return self.inner.cost_summary()

    def flush(self) -> None:
        self.inner.flush()


def _source(config: SourceConfig) -> SourcePort:
    server = create_server()
    return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)


class _Factory:
    def __init__(self, *revisions: BaseModel) -> None:
        self.revisions = revisions

    def __call__(self, context: AgentRunContext) -> LLMPort:
        return FakeLLM(
            {
                AgentRole.RISK_ANALYST: [RISK, *self.revisions],
                AgentRole.FINANCE_ANALYST: [FinanceAnalystOutput()],
                AgentRole.SCOPE_ANALYST: [ScopeAnalystOutput()],
                AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED,
            },
            tracer=context.tracer,
            usage=Usage(input_tokens=1000, output_tokens=200),
            cost_usd=Decimal("0.05"),
        )


@dataclass
class _Run:
    started: StartedRun
    errors: tuple[ErrorLogEntry, ...]
    tracers: list[_KeptTracer]

    def section(self, key: str) -> str:
        page = self.started.report_path.read_text(encoding="utf-8")
        start = page.index(f'id="section-{key}"')
        return page[start : page.index("</section>", start)]

    def speaker_entries(self) -> list[ErrorLogEntry]:
        return [e for e in self.errors if e.error_type is ErrorType.WRONG_SPEAKER]

    def revision_events(self) -> list[TraceEvent]:
        [tracer] = self.tracers
        return [e for e in tracer.events if e.name == REVISION_EVENT]

    def recheck_events(self) -> list[TraceEvent]:
        [tracer] = self.tracers
        return [e for e in tracer.events if e.name == RECHECK_EVENT]


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def _run(config_dir: Path, runs: Path, factory: _Factory) -> _Run:
    tracers: list[_KeptTracer] = []

    def tracer_factory(run_id: str) -> TracePort:
        tracer = _KeptTracer(build_tracer(run_id, env={}))
        tracers.append(tracer)
        return tracer

    started = run_weekly(
        draft_pack=False,
        program_id="PRG-ERP",
        week=WEEK,
        config_dir=config_dir,
        runs_dir=runs,
        env={},
        source_factory=_source,
        clock=_Clock(),
        tracer_factory=tracer_factory,
        llm_factory=factory,
    )
    errors = SqliteState(runs).error_log("PRG-ERP", started.record.run_id)
    return _Run(started, errors, tracers)


def test_a_misattribution_repeated_on_both_revisions_is_shown_unverified(
    config_dir: Path, tmp_path: Path
) -> None:
    repeat = _revision(OWNER, "Process Owner")
    run = _run(config_dir, tmp_path / "runs", _Factory(repeat, repeat))

    entries = run.speaker_entries()
    assert [e.found_by for e in entries] == ["speaker_ids_match"] * 3
    assert all(e.source_refs == (U06, OWNER, ARCHITECT) for e in entries)
    events = run.revision_events()
    assert len(events) == 2
    assert all(e.metadata["checks"] == ("speaker_ids_match",) for e in events)
    assert [e.metadata["still_failing"] for e in run.recheck_events()] == [(LOCATION,)] * 2

    reason = (
        f"Unverified: speaker_ids_match: utterance {U06} was said by Speaker ID {ARCHITECT},"
        f" not Speaker ID {OWNER}"
    )
    raid = run.section("raid")
    assert "The Process Owner warned" in raid
    assert reason in raid
    gate = run.section("verification_gate")
    assert f"<code>{LOCATION}</code>: The Process Owner warned" in gate
    assert reason in gate
    assert "Revisions made: 2. Unverified Claims: 1." in gate
    # The Risk's Signal rests on the unverified statement: marked in the Signals section too.
    assert reason in run.section("signals")
    # The run record's budget counts both revision calls: three analysts + two revisions.
    budget = run.started.record.agent_budget
    assert budget is not None
    assert (budget.calls, budget.cost_usd) == (5, Decimal("0.25"))


def test_a_misattribution_fixed_on_the_first_revision_is_shown_verified(
    config_dir: Path, tmp_path: Path
) -> None:
    run = _run(
        config_dir, tmp_path / "runs", _Factory(_revision(ARCHITECT, "Integration Architect"))
    )

    assert [e.found_by for e in run.speaker_entries()] == ["speaker_ids_match"]
    assert len(run.revision_events()) == 1
    [recheck] = run.recheck_events()
    assert recheck.metadata["passed"] == (LOCATION,)
    raid = run.section("raid")
    assert "The Integration Architect warned" in raid
    assert "Unverified" not in raid
    gate = run.section("verification_gate")
    assert "Revisions made: 1. Unverified Claims: 0." in gate
    assert "Every Claim passed." in gate
    page = run.started.report_path.read_text(encoding="utf-8")
    assert "Unverified:" not in page


def test_no_section_says_the_gate_is_not_built(config_dir: Path, tmp_path: Path) -> None:
    run = _run(
        config_dir, tmp_path / "runs", _Factory(_revision(ARCHITECT, "Integration Architect"))
    )
    page = run.started.report_path.read_text(encoding="utf-8")

    assert NOT_VERIFIED not in page
    assert "Not yet verified" not in page
    assert "Verification gate" in page
