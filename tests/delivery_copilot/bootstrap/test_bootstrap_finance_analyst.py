"""AC: week 8 with the Finance Analyst step and the fake model explains the numbers (Story 3.6).

The Weekly Run reads seed 42 through the real MCP source in process; the model is the fake
LLM with one canned Finance Analyst output. During the call the fake asks the
``hours_by_work_item`` tool for the Finance Workstream, as the model would, so the run's
Fact Registry holds the tool's facts before the checks run. The section must show each
explanation with its topic, basis label and the values code put in place of the fact
tokens, and the category 7 proposal anchored to the answer key's "Hours on wrong Work Item"
Work Item. A canned output with a literal number or an unknown fact ID goes through the
verification gate (Story 3.9): the Error Log holds one entry per failed check, a revision that
fixes the Claim puts it in place, and one still failing is shown marked "Unverified" with the
failing checks; nothing is withheld any more.
"""

from __future__ import annotations

import shutil
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from fake_support_verifier import ALL_SUPPORTED
from mcp import Client
from pydantic import BaseModel

from delivery_contracts.answer_key import AnswerKey, DataDefectType, SignalCategory
from delivery_contracts.claim_revision import ClaimRevisionOutput, RevisedClaim
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import fact_id
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import FactCitation
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.agents.query_tools import hours_tool
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.finance_analyst import finance_analyst_step
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import run_weekly
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.tracing import Usage
from delivery_copilot.ports.llm import LLMPort, LLMRequest
from delivery_copilot.ports.source import SourcePort
from mcp_delivery_data.server import create_server

WEEK = 8
NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[3]
MARGIN = "margin_vs_plan.program"
FINANCE_WORKSTREAM = "WS-FIN"


def _wrong_work_item() -> str:
    key = AnswerKey.model_validate_json(
        (ROOT / "evals" / "answer_keys" / "42" / "answer_key.json").read_text(encoding="utf-8")
    )
    [work_item_id] = next(
        d.work_item_ids
        for week in key.weeks
        if week.week == WEEK
        for d in week.data_defects
        if d.defect_type is DataDefectType.HOURS_ON_WRONG_WORK_ITEM
    )
    return work_item_id


WRONG = _wrong_work_item()
HOURS = fact_id("work_item_logged_hours", "work_item", WRONG)


def _output(margin_text: str, hours_fact: str = HOURS) -> FinanceAnalystOutput:
    work_item = {"kind": "work_item", "work_item_id": WRONG}
    return FinanceAnalystOutput.model_validate(
        {
            "explanations": [
                {
                    "topic": "margin",
                    "statement": {
                        "text": margin_text,
                        "basis": "fact",
                        "citations": [{"kind": "fact", "fact_id": MARGIN}],
                    },
                },
                {
                    "topic": "burn",
                    "statement": {
                        "text": f"{WRONG} took [[fact:{hours_fact}]] from a Lead of another"
                        " Workstream",
                        "basis": "inference",
                        "citations": [work_item, {"kind": "fact", "fact_id": hours_fact}],
                    },
                    "anchors": {"workstream_ids": [FINANCE_WORKSTREAM]},
                },
            ],
            "signals": [
                {
                    "category": 7,
                    "anchors": {"work_item_ids": [WRONG]},
                    "reason": {
                        "text": f"A full week was booked on {WRONG}, outside the staffed"
                        " Workstream, while the person's own Work Items got none",
                        "basis": "fact",
                        "citations": [work_item],
                    },
                }
            ],
        }
    )


CLEAN = _output(f"Margin vs plan is [[fact:{MARGIN}]]")


class _Clock:
    def now(self) -> datetime:
        return NOW


def _source(config: SourceConfig) -> SourcePort:
    server = create_server()
    return McpSource(lambda: Client(server), timeout_seconds=config.timeout_seconds)


class _ToolCallingFake:
    """The fake model, which first asks the hours tool as the real model would."""

    def __init__(self, fake: FakeLLM) -> None:
        self.fake = fake
        self.answers: list[str] = []

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        result: dict[str, Any] = await hours_tool.handler({"workstream_id": FINANCE_WORKSTREAM})
        self.answers.append(result["content"][0]["text"])
        return await self.fake.call(request)


class _Factory:
    def __init__(self, output: BaseModel, *revisions: BaseModel) -> None:
        self.outputs = (output, *revisions)
        self.llms: list[_ToolCallingFake] = []

    def __call__(self, context: AgentRunContext) -> LLMPort:
        fake = FakeLLM(
            {
                AgentRole.FINANCE_ANALYST: list(self.outputs),
                AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED,
            },
            tracer=context.tracer,
            usage=Usage(input_tokens=1000, output_tokens=200),
            cost_usd=Decimal("0.05"),
        )
        llm = _ToolCallingFake(fake)
        self.llms.append(llm)
        return llm


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def _run(config_dir: Path, runs: Path, factory: _Factory) -> StartedRun:
    return run_weekly(
        draft_pack=False,
        program_id="PRG-ERP",
        week=WEEK,
        config_dir=config_dir,
        runs_dir=runs,
        env={},
        source_factory=_source,
        clock=_Clock(),
        tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        agent_steps=(finance_analyst_step(),),
        llm_factory=factory,
    )


def _section(started: StartedRun) -> str:
    page = started.report_path.read_text(encoding="utf-8")
    start = page.index('id="section-finance_analyst"')
    return page[start : page.index("</section>", start)]


def test_week_8_shows_the_explanations_and_the_wrong_work_item_proposal(
    config_dir: Path, tmp_path: Path
) -> None:
    factory = _Factory(CLEAN)
    started = _run(config_dir, tmp_path / "runs", factory)
    section = _section(started)

    [llm] = factory.llms
    assert HOURS in llm.answers[0]  # the tool registered the fact during the call
    margin = resolve_fact(started.computed.registry, MARGIN)
    hours = resolve_fact(started.computed.registry, HOURS)
    # The analyst's Signal is numbered in the run's merge, like every other Signal.
    [signal_id] = [
        s.signal_id
        for s in started.signals
        if s.category is SignalCategory.DATA_QUALITY and s.anchors.work_item_ids == (WRONG,)
    ]
    for needle in (
        f'<strong>Margin</strong>: Margin vs plan is <a href="#{margin.anchor}">{margin.text}</a>',
        f'<strong>Burn</strong>: {WRONG} took <a href="#{hours.anchor}">{hours.text}</a>',
        "[fact]",
        "[inference]",
        f"About: Workstream {FINANCE_WORKSTREAM}.",
        f"<strong>{signal_id} (category 7, Low)</strong>: A full week was booked on",
        f"Anchors: Work Item {WRONG}.",
        f'id="{hours.anchor}"',
    ):
        assert needle in section, needle
    assert "[[fact:" not in section
    errors = SqliteState(tmp_path / "runs").error_log("PRG-ERP", started.record.run_id)
    assert [e for e in errors if e.found_by in {"no_literal_numbers", "fact_ids_known"}] == []


@pytest.mark.parametrize(
    ("output", "checks"),
    [
        (_output("Burn is 112% of plan"), {"no_literal_numbers": ErrorType.NUMBER_MISMATCH}),
        (
            _output(f"Margin vs plan is [[fact:{MARGIN}]]", hours_fact="margin_vs_plan.ws_x"),
            {"fact_ids_known": ErrorType.WRONG_CITATION},
        ),
        (
            _output("Burn is 112% of plan", hours_fact="margin_vs_plan.ws_x"),
            {
                "no_literal_numbers": ErrorType.NUMBER_MISMATCH,
                "fact_ids_known": ErrorType.WRONG_CITATION,
            },
        ),
    ],
)
def test_a_failing_output_is_kept_unverified_and_each_failed_check_is_logged(
    config_dir: Path, tmp_path: Path, output: FinanceAnalystOutput, checks: dict[str, ErrorType]
) -> None:
    # No revision is canned: the fake's revision call fails and ends the loop.
    started = _run(config_dir, tmp_path / "runs", _Factory(output))
    section = _section(started)

    assert "withheld" not in section
    assert "Unverified: " in section
    for check in checks:
        assert f"{check}: " in section
    assert f"Work Item {WRONG}" in section  # the Signal is merged and shown
    errors = SqliteState(tmp_path / "runs").error_log("PRG-ERP", started.record.run_id)
    found = {e.found_by: e.error_type for e in errors if e.found_by in checks}
    assert found == checks
    assert len([e for e in errors if e.found_by in checks]) == len(checks)
    assert [e.error_type for e in errors if e.found_by == "agent_call"] == [
        ErrorType.AGENT_CALL_FAILED
    ]
    assert all("112" not in e.detail for e in errors)


def test_a_revision_that_fixes_the_claim_puts_it_in_place(config_dir: Path, tmp_path: Path) -> None:
    fixed = ClaimRevisionOutput(
        claims=(
            RevisedClaim(
                location="explanations[0].statement",
                text=f"Margin vs plan is [[fact:{MARGIN}]]",
                citations=(FactCitation(fact_id=MARGIN),),
            ),
        )
    )
    started = _run(config_dir, tmp_path / "runs", _Factory(_output("Burn is 112% of plan"), fixed))
    section = _section(started)

    margin = resolve_fact(started.computed.registry, MARGIN)
    assert (
        f'<strong>Margin</strong>: Margin vs plan is <a href="#{margin.anchor}">{margin.text}</a>'
    ) in section
    assert "Unverified" not in section
    assert "112" not in section
    errors = SqliteState(tmp_path / "runs").error_log("PRG-ERP", started.record.run_id)
    assert [e.found_by for e in errors if e.found_by == "no_literal_numbers"] == [
        "no_literal_numbers"
    ]


def test_an_explicit_code_only_run_calls_no_analyst(config_dir: Path, tmp_path: Path) -> None:
    started = run_weekly(
        draft_pack=False,
        agent_steps=(),
        program_id="PRG-ERP",
        week=WEEK,
        config_dir=config_dir,
        runs_dir=tmp_path / "runs",
        env={},
        source_factory=_source,
        clock=_Clock(),
        tracer_factory=lambda run_id: build_tracer(run_id, env={}),
    )
    assert "The Finance Analyst did not run in this run." in _section(started)
