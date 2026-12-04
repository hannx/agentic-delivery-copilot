"""AC: week 5 with the Risk Analyst step and the fake model shows scored Risks (Story 3.5).

The Weekly Run reads seed 42 through the real MCP source in process; the model is the fake
LLM with one canned Risk Analyst output. The RAID section of the page must show each Risk's
Risk ID, Risk Score or range with "DM to decide", anchors, evidence strength, basis labels
and Escalation, beside the code Signal. A failed analyst call leaves the code Signal and
one note.

Hand-checked: MS-05 is on time in week 5, but its penalty plus bonus (30,750) is 3% of the
contract value (1,025,000), at or above the 2.5% minimum for impact 5. With likelihood 4,
the first Risk is 4 x 5 = 20, Critical: a proposed Escalation. The second Risk, L3-4 x I4,
scores 12 to 16, Elevated to High: DM to decide.
"""

from __future__ import annotations

import json
import shutil
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fake_support_verifier import ALL_SUPPORTED
from mcp import Client
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.risk_analyst import risk_analyst_step
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import run_weekly
from delivery_copilot.domain.tracing import Usage
from delivery_copilot.ports.llm import LLMCallError, LLMPort
from delivery_copilot.ports.source import SourcePort
from mcp_delivery_data.server import create_server

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
WORK_ITEM = {"kind": "work_item", "work_item_id": "INT-819"}
UTTERANCE = {"kind": "utterance", "utterance_id": "TR-05-2-U02", "speaker_id": "P-007"}
FACT = {"kind": "fact", "fact_id": "contract_value.program"}

CANNED = RiskAnalystOutput.model_validate(
    {
        "raid_entries": [
            {
                "raid_type": "Risk",
                "description": {
                    "text": "The legacy item extract is Blocked, so the rehearsal load may fail",
                    "basis": "fact",
                    "citations": [WORK_ITEM],
                },
                "anchors": {
                    "dependency_ids": ["DEP-01"],
                    "work_item_ids": ["INT-819"],
                    "milestone_ids": ["MS-05"],
                },
                "likelihood": {
                    "low": 4,
                    "anchors": ["L4"],
                    "reason": {
                        "text": "DEP-01 is Blocked",
                        "basis": "fact",
                        "citations": [WORK_ITEM],
                    },
                },
                "impact": {
                    "low": 3,
                    "anchors": ["I3"],
                    "reason": {"text": "The rehearsal may slip", "basis": "inference"},
                },
            },
            {
                "raid_type": "Risk",
                "description": {
                    "text": "Finance configuration may slip into testing",
                    "basis": "hypothesis",
                },
                "anchors": {"work_item_ids": ["FIN-484"]},
                "likelihood": {
                    "low": 3,
                    "high": 4,
                    "anchors": ["L3", "L4"],
                    "reason": {
                        "text": "Said to be in progress with no blockers",
                        "basis": "fact",
                        "citations": [UTTERANCE],
                    },
                    "settling_evidence": "Next week's status of FIN-484",
                },
                "impact": {
                    "low": 4,
                    "anchors": ["I4"],
                    "reason": {
                        "text": "See [[fact:contract_value.program]]",
                        "basis": "fact",
                        "citations": [FACT],
                    },
                },
            },
        ],
        "rag_statuses": [
            {
                "subject_type": "Milestone",
                "subject_id": "MS-05",
                "status": "Amber",
                "reason": {"text": "DEP-01 is Blocked", "basis": "fact", "citations": [WORK_ITEM]},
            }
        ],
    }
)


class _Clock:
    def now(self) -> datetime:
        return NOW


def _source(config: SourceConfig) -> SourcePort:
    server = create_server()
    return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)


class _FakeFactory:
    def __init__(self, output: BaseModel | BaseException) -> None:
        self.output = output
        self.fakes: list[FakeLLM] = []

    def __call__(self, context: AgentRunContext) -> LLMPort:
        fake = FakeLLM(
            {AgentRole.RISK_ANALYST: [self.output], AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED},
            tracer=context.tracer,
            usage=Usage(input_tokens=1000, output_tokens=200),
            cost_usd=Decimal("0.05"),
        )
        self.fakes.append(fake)
        return fake


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def _run(config_dir: Path, runs: Path, factory: _FakeFactory) -> StartedRun:
    return run_weekly(
        draft_pack=False,
        program_id="PRG-ERP",
        week=5,
        config_dir=config_dir,
        runs_dir=runs,
        env={},
        source_factory=_source,
        clock=_Clock(),
        tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        agent_steps=(risk_analyst_step(),),
        llm_factory=factory,
    )


def _raid(started: StartedRun) -> str:
    page = started.report_path.read_text(encoding="utf-8")
    start = page.index('id="section-raid"')
    return page[start : page.index("</section>", start)]


def test_week_5_shows_the_analysts_scored_risks_beside_the_code_signal(
    config_dir: Path, tmp_path: Path
) -> None:
    factory = _FakeFactory(CANNED)
    started = _run(config_dir, tmp_path / "runs", factory)
    raid = _raid(started)

    code_raid = [s for s in started.computed.signals if s.anchors.dependency_ids == ("DEP-01",)]
    [code_signal] = code_raid
    assert code_signal.signal_id in raid
    # The first Risk shares DEP-01 with the code Signal: it merges into it and its Risk ID
    # is that Signal's ID. The second is new and numbered after every code Signal.
    count = len(started.computed.signals)
    risk_ids = [code_signal.signal_id, f"SIG-005-{count + 1:03d}"]
    for needle in (
        "Risks proposed by the Risk Analyst, scored by code",
        f"<strong>{risk_ids[0]}</strong>",
        "Risk Score 20, Critical; proposed Escalation",
        f"<strong>Proposed Escalation:</strong> {risk_ids[0]} (Critical).",
        "milestone penalty and bonus at stake, 3.0% of contract value",
        f"<strong>{risk_ids[1]}</strong>",
        "Risk Score 12\N{EN DASH}16, Elevated to High (DM to decide)",
        "Likelihood 4 (L4 Likely)",
        "Likelihood 3\N{EN DASH}4 (L3 Moderate, L4 Likely)",
        "(I4 Major)",
        "Anchors: Dependency DEP-01, Work Item INT-819, Milestone MS-05.",
        "independent Citations",
        "[fact]",
        "[inference]",
        "[hypothesis]",
        "Milestone MS-05: Amber",
    ):
        assert needle in raid, needle

    # The request: the prompt file, the Risk Analyst role, selected records only.
    request = factory.fakes[0].requests[0]
    assert request.role is AgentRole.RISK_ANALYST
    document: dict[str, Any] = json.loads(request.user_prompt)
    assert document["week"] == 5
    assert "skus" not in document
    saved = json.loads((started.run_folder / "run.json").read_text())
    assert saved["agent_budget"]["calls"] == 2  # the analyst and the support verifier


def test_a_failed_analyst_call_keeps_the_code_signal_and_one_note(
    config_dir: Path, tmp_path: Path
) -> None:
    # Any failed call, e.g. the error the SDK adapter raises for output that does not fit
    # the schema (see tests/delivery_contracts/test_raid.py for that validation).
    factory = _FakeFactory(LLMCallError("structured output does not fit RiskAnalystOutput"))
    started = _run(config_dir, tmp_path / "runs", factory)
    raid = _raid(started)

    assert "Risk Analyst: Failed: the agent call did not complete." in raid
    assert raid.count("Risk Analyst: ") == 1
    assert "Risks proposed by the Risk Analyst" not in raid
    assert any(signal.signal_id in raid for signal in started.computed.signals)


def test_an_explicit_code_only_run_calls_no_analyst(config_dir: Path, tmp_path: Path) -> None:
    started = run_weekly(
        draft_pack=False,
        agent_steps=(),
        program_id="PRG-ERP",
        week=5,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_source,
        clock=_Clock(),
        tracer_factory=lambda run_id: build_tracer(run_id, env={}),
    )

    assert "Risk Analyst" not in _raid(started)
    assert json.loads((started.run_folder / "run.json").read_text())["agent_budget"] is None
