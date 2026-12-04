"""AC: weeks 5 and 6 with the Scope Analyst step and the fake model show CR Candidates (3.7).

The Weekly Run reads seed 42 through the real MCP source in process; the model is the fake
LLM with one canned Scope Analyst output. The scope section of the page must show each CR
Candidate with its CR Candidate ID (its category 4 Signal's ID), source type, basis label and
Citation. A failed analyst call leaves one note and the Reopened Work Items section.

Hand-checked: in week 5, TR-05-1-U08 (Speaker ID P-009) says the client asked for a second
approval step on SCM-565, which is Done: a Transcript phrase and a Contradiction. In week 6,
FIN-481 is the only reopened Work Item; TR-06-2-U05 (Speaker ID P-001) says the client asked
for three more reports. A judgement on any other Work Item is ignored.
"""

from __future__ import annotations

import json
import shutil
import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fake_support_verifier import ALL_SUPPORTED
from mcp import Client
from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig, SourceConfig
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.scope_analyst import scope_analyst_step
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import run_weekly
from delivery_copilot.domain.report_section_scope import DM_DECIDES_TEXT
from delivery_copilot.domain.tracing import Usage
from delivery_copilot.ports.llm import LLMCallError, LLMPort
from delivery_copilot.ports.source import SourcePort
from mcp_delivery_data.server import create_server

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
WEEK_5_SAID = {"kind": "utterance", "utterance_id": "TR-05-1-U08", "speaker_id": "P-009"}
DONE_ITEM = {"kind": "work_item", "work_item_id": "SCM-565"}
WEEK_6_SAID = {"kind": "utterance", "utterance_id": "TR-06-2-U05", "speaker_id": "P-001"}
REOPENED = {"kind": "work_item", "work_item_id": "FIN-481"}

WEEK_5 = ScopeAnalystOutput.model_validate(
    {
        "cr_candidates": [
            {
                "source_type": "Transcript phrase",
                "description": {
                    "text": "The client asked for a second approval step",
                    "basis": "fact",
                    "citations": [WEEK_5_SAID],
                },
            },
            {
                "source_type": "Contradiction",
                "description": {
                    "text": "Work continues on a Work Item recorded as Done",
                    "basis": "inference",
                    "citations": [WEEK_5_SAID, DONE_ITEM],
                },
            },
        ]
    }
)
WEEK_6 = ScopeAnalystOutput.model_validate(
    {
        "reopened_judgements": [
            {
                "work_item_id": "FIN-481",
                "verdict": "outside",
                "reason": {
                    "text": "Three more reports go beyond its acceptance criteria",
                    "basis": "inference",
                    "citations": [REOPENED, WEEK_6_SAID],
                },
            },
            {
                "work_item_id": "FIN-502",
                "verdict": "outside",
                "reason": {
                    "text": "Not reopened",
                    "basis": "hypothesis",
                    "citations": [{"kind": "work_item", "work_item_id": "FIN-502"}],
                },
            },
        ]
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
            {AgentRole.SCOPE_ANALYST: [self.output], AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED},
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


def _run(config_dir: Path, runs: Path, week: int, factory: _FakeFactory) -> StartedRun:
    return run_weekly(
        draft_pack=False,
        program_id="PRG-ERP",
        week=week,
        config_dir=config_dir,
        runs_dir=runs,
        env={},
        source_factory=_source,
        clock=_Clock(),
        tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        agent_steps=(scope_analyst_step(),),
        llm_factory=factory,
    )


def _section(started: StartedRun, key: str) -> str:
    page = started.report_path.read_text(encoding="utf-8")
    start = page.index(f'id="section-{key}"')
    return page[start : page.index("</section>", start)]


def _first_id(started: StartedRun, week: int) -> int:
    # Every code Signal is new (no previous final week): CR Candidate IDs follow them.
    return len([s for s in started.computed.signals if s.week == week]) + 1


def test_week_6_shows_the_reopened_work_item_as_a_cr_candidate(
    config_dir: Path, tmp_path: Path
) -> None:
    factory = _FakeFactory(WEEK_6)
    started = _run(config_dir, tmp_path / "runs", 6, factory)
    scope = _section(started, "scope")

    cr_id = f"SIG-006-{_first_id(started, 6):03d}"
    for needle in (
        "CR Candidates proposed by the Scope Analyst",
        DM_DECIDES_TEXT,
        f"<strong>{cr_id}</strong> (Reopened Work Item)",
        "Three more reports go beyond its acceptance criteria",
        "[inference]",
        "Citations: Work Item FIN-481, Utterance TR-06-2-U05 (Speaker ID P-001).",
        "Judgements ignored",
        "<strong>FIN-502</strong>",
    ):
        assert needle in scope, needle
    assert "Change Request" not in scope.replace(DM_DECIDES_TEXT, "")

    # The request: the Scope Analyst role, the reopened Work Item and selected records only.
    request = factory.fakes[0].requests[0]
    assert request.role is AgentRole.SCOPE_ANALYST
    document: dict[str, Any] = json.loads(request.user_prompt)
    assert document["week"] == 6
    assert [i["work_item_id"] for i in document["reopened_work_items"]] == ["FIN-481"]
    assert "skus" not in document
    with (config_dir / "PRG-ERP.toml").open("rb") as file:
        limits = ProgramConfig.model_validate(tomllib.load(file)).analyst_inputs
    assert len(document["work_items"]) <= limits.max_work_items
    assert len(document["utterances"]) <= limits.max_utterances


def test_week_5_shows_a_phrase_and_a_contradiction(config_dir: Path, tmp_path: Path) -> None:
    started = _run(config_dir, tmp_path / "runs", 5, _FakeFactory(WEEK_5))
    scope = _section(started, "scope")

    first = _first_id(started, 5)
    for needle in (
        f"<strong>SIG-005-{first:03d}</strong> (Transcript phrase)",
        "Citations: Utterance TR-05-1-U08 (Speaker ID P-009).",
        f"<strong>SIG-005-{first + 1:03d}</strong> (Contradiction)",
        "Citations: Utterance TR-05-1-U08 (Speaker ID P-009), Work Item SCM-565.",
        "[fact]",
    ):
        assert needle in scope, needle


def test_a_failed_call_leaves_one_note_and_the_reopened_list(
    config_dir: Path, tmp_path: Path
) -> None:
    factory = _FakeFactory(LLMCallError("structured output does not fit ScopeAnalystOutput"))
    started = _run(config_dir, tmp_path / "runs", 6, factory)
    scope = _section(started, "scope")

    assert "Scope Analyst: Failed: the agent call did not complete." in scope
    assert scope.count("Scope Analyst: ") == 1
    assert "CR Candidates proposed" not in scope
    assert "FIN-481" in _section(started, "reopened_work_items")


def test_an_explicit_code_only_run_calls_no_analyst(config_dir: Path, tmp_path: Path) -> None:
    started = run_weekly(
        draft_pack=False,
        agent_steps=(),
        program_id="PRG-ERP",
        week=6,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_source,
        clock=_Clock(),
        tracer_factory=lambda run_id: build_tracer(run_id, env={}),
    )

    assert "Scope Analyst" not in _section(started, "scope")
    assert json.loads((started.run_folder / "run.json").read_text())["agent_budget"] is None
