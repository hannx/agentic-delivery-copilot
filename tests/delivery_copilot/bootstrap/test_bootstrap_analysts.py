"""AC (Story 3.8): the three analysts run in parallel and their Signals are merged by code.

The Weekly Run reads seed 42 through the real MCP source in process; the model is the fake
LLM with one canned output per analyst, wrapped so that each call waits until all three
are in flight. Code merges the analysts' Signals with its own, numbers every Signal once and
gates RAG Statuses on their data.

Hand-checked on week 5: code raises a category 5 Signal on DEP-01 (blocked, critical path).
The Risk Analyst's first Risk is anchored to DEP-01 as well, so it merges into that Signal
and its Risk ID is that Signal's ID. Its second Risk (FIN-484) links nothing: a new ID after
every code Signal. The Scope Analyst's Transcript phrase becomes a CR Candidate whose ID is
its Signal's ID.
"""

from __future__ import annotations

import shutil
from collections import Counter
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
import pytest
from fake_support_verifier import ALL_SUPPORTED
from mcp import Client
from pydantic import BaseModel

from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.agents.dm_request import DM_REQUEST_RULE
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.weekly_run import StartedRun
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import finalise_weekly, run_weekly
from delivery_copilot.domain.history import SignalStatus
from delivery_copilot.domain.tracing import Usage
from delivery_copilot.ports.llm import LLMCallError, LLMPort, LLMRequest
from delivery_copilot.ports.source import SourcePort
from mcp_delivery_data.server import create_server

START = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
DEP_ITEM = {"kind": "work_item", "work_item_id": "INT-819"}
SAID = {"kind": "utterance", "utterance_id": "TR-05-2-U02", "speaker_id": "P-007"}
MARGIN = "margin_vs_plan.program"
REQUEST = "Focus on cutover"


def _statement(text: str, *citations: dict[str, str], answers: bool = False) -> dict[str, Any]:
    basis = "fact" if citations else "inference"
    return {"text": text, "basis": basis, "citations": list(citations), "answers_request": answers}


def _risk(text: str, anchors: dict[str, list[str]], *, answers: bool) -> dict[str, Any]:
    return {
        "raid_type": "Risk",
        "description": _statement(text, DEP_ITEM, answers=answers),
        "anchors": anchors,
        "likelihood": {"low": 4, "anchors": ["L4"], "reason": _statement("Blocked", DEP_ITEM)},
        "impact": {"low": 3, "anchors": ["I3"], "reason": _statement("The rehearsal may slip")},
    }


RISK = RiskAnalystOutput.model_validate(
    {
        "raid_entries": [
            _risk(
                "The legacy extract is Blocked, so the rehearsal load may fail",
                {"dependency_ids": ["DEP-01"], "work_item_ids": ["INT-819"]},
                answers=True,
            ),
            _risk(
                "Finance configuration may slip into testing",
                {"work_item_ids": ["FIN-484"]},
                answers=False,
            ),
        ],
        "rag_statuses": [
            {
                "subject_type": "Workstream",
                "subject_id": "WS-FIN",
                "status": "Green",
                "reason": _statement("Finance work is on plan", DEP_ITEM),
            },
            {
                "subject_type": "Milestone",
                "subject_id": "MS-05",
                "status": "Amber",
                "reason": _statement("DEP-01 is Blocked", DEP_ITEM),
            },
        ],
    }
)
FINANCE = FinanceAnalystOutput.model_validate(
    {
        "explanations": [
            {
                "topic": "margin",
                "statement": {
                    "text": f"Margin vs plan is [[fact:{MARGIN}]]",
                    "basis": "fact",
                    "citations": [{"kind": "fact", "fact_id": MARGIN}],
                },
            }
        ]
    }
)
SCOPE = ScopeAnalystOutput.model_validate(
    {
        "cr_candidates": [
            {
                "source_type": "Transcript phrase",
                "description": _statement(
                    "One more extract was called a small add", SAID, answers=True
                ),
            }
        ]
    }
)


class _Clock:
    """Each reading one second later, so each run gets its own run ID."""

    def __init__(self) -> None:
        self.ticks = 0

    def now(self) -> datetime:
        self.ticks += 1
        return START + timedelta(seconds=self.ticks)


def _source(config: SourceConfig) -> SourcePort:
    server = create_server()
    return McpSource(
        lambda: Client(server),
        timeout_seconds=config.timeout_seconds,
        disabled_operations=config.disabled_operations,
    )


class _AllInFlight:
    """The fake model, each call waiting until every expected call is in flight."""

    def __init__(self, fake: FakeLLM, expected: int) -> None:
        self.fake = fake
        self.expected = expected
        self.in_flight = 0
        self.most_in_flight = 0
        self.started = anyio.Event()

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        self.in_flight += 1
        self.most_in_flight = max(self.most_in_flight, self.in_flight)
        if self.in_flight == self.expected:
            self.started.set()
        with anyio.fail_after(10):
            await self.started.wait()
        self.in_flight -= 1
        return await self.fake.call(request)


class _Factory:
    def __init__(self, finance: BaseModel | BaseException = FINANCE) -> None:
        self.finance = finance
        self.llms: list[_AllInFlight] = []

    def __call__(self, context: AgentRunContext) -> LLMPort:
        fake = FakeLLM(
            {
                AgentRole.RISK_ANALYST: [RISK],
                AgentRole.FINANCE_ANALYST: [self.finance],
                AgentRole.SCOPE_ANALYST: [SCOPE],
                AgentRole.SUPPORT_VERIFIER: ALL_SUPPORTED,
            },
            tracer=context.tracer,
            usage=Usage(input_tokens=1000, output_tokens=200),
            cost_usd=Decimal("0.05"),
        )
        llm = _AllInFlight(fake, expected=3)
        self.llms.append(llm)
        return llm

    def requests(self) -> dict[AgentRole, LLMRequest[Any]]:
        [llm] = self.llms
        return {
            request.role: request
            for request in llm.fake.requests
            if request.role is not AgentRole.SUPPORT_VERIFIER
        }


@pytest.fixture
def config_dir(tmp_path: Path, repo_root: Path) -> Path:
    folder = tmp_path / "programs"
    shutil.copytree(repo_root / "config" / "programs", folder)
    return folder


def _run(  # the run's options a test varies
    config_dir: Path,
    runs: Path,
    factory: _Factory,
    *,
    week: int = 5,
    request: str | None = None,
    clock: _Clock | None = None,
    disabled: tuple[SourceOperation, ...] = (),
) -> StartedRun:
    return run_weekly(
        draft_pack=False,
        program_id="PRG-ERP",
        week=week,
        request=request,
        config_dir=config_dir,
        runs_dir=runs,
        env={},
        source_factory=_source,
        clock=clock or _Clock(),
        tracer_factory=lambda run_id: build_tracer(run_id, env={}),
        disabled_operations=disabled,
        llm_factory=factory,
    )


def _section(started: StartedRun, key: str) -> str:
    page = started.report_path.read_text(encoding="utf-8")
    start = page.index(f'id="section-{key}"')
    return page[start : page.index("</section>", start)]


def _dep_01_code_signal(started: StartedRun) -> str:
    [signal] = [s for s in started.computed.signals if s.anchors.dependency_ids == ("DEP-01",)]
    return signal.signal_id


def test_week_5_runs_the_three_analysts_together_and_merges_their_signals(
    config_dir: Path, tmp_path: Path
) -> None:
    factory = _Factory()
    runs = tmp_path / "runs"
    started = _run(config_dir, runs, factory)

    [llm] = factory.llms
    assert llm.most_in_flight == 3
    stored = SqliteState(runs).stored_run("PRG-ERP", started.record.run_id)
    assert stored is not None
    ids = [tracked.signal.signal_id for tracked in stored.signals]
    assert not [i for i, n in Counter(ids).items() if n > 1]
    assert len(stored.signals) > len(started.computed.signals)  # analysts' Signals stored
    dep_01 = _dep_01_code_signal(started)
    raid = _section(started, "raid")
    assert f"<strong>{dep_01}</strong>: The legacy extract is Blocked" in raid
    second = f"SIG-005-{len(started.computed.signals) + 1:03d}"
    assert f"<strong>{second}</strong>: Finance configuration may slip" in raid
    scope = _section(started, "scope")
    [candidate] = [s for s in started.signals if s.description.startswith("CR Candidate")]
    assert f"<strong>{candidate.signal_id}</strong> (Transcript phrase)" in scope
    assert candidate.signal_id in ids

    signals = _section(started, "signals")
    for needle in (
        "Signals by Signal Category",
        "<h3>5 Risk and status</h3>",
        f"<td><strong>{dep_01}</strong></td>",
        "Code, Risk Analyst",
        "Scope Analyst",
        "Work Item INT-819",
        "Utterance TR-05-2-U02 (Speaker ID P-007)",
    ):
        assert needle in signals, needle
    for needle in ("RAG Status proposals", "Milestone MS-05: Amber", "Workstream WS-FIN: Green"):
        assert needle in raid, needle
    assert "<strong>Margin</strong>: Margin vs plan is" in _section(started, "finance_analyst")
    page = started.report_path.read_text(encoding="utf-8")
    record = started.record
    assert record.finished_at is not None
    # The ticking clock: one second per reading, from the run's start to its merged Signals.
    seconds = int((record.finished_at - record.created_at).total_seconds())
    assert seconds > 0
    assert f"<dt>Duration</dt><dd>{seconds} s</dd>" in page
    assert "USD 0.2500, 5 agent calls" in page  # three analysts, two verifier calls


def test_week_6_after_final_week_5_keeps_the_risks_id_as_ongoing(
    config_dir: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    clock = _Clock()
    week_5 = _run(config_dir, runs, _Factory(), clock=clock)
    finalise_weekly(run_id=week_5.record.run_id, program_id="PRG-ERP", runs_dir=runs, clock=clock)
    week_6 = _run(config_dir, runs, _Factory(), week=6, clock=clock)

    def fin_484(started: StartedRun) -> str:
        [signal] = [s for s in started.signals if s.anchors.work_item_ids == ("FIN-484",)]
        return signal.signal_id

    risk_id = fin_484(week_5)
    assert fin_484(week_6) == risk_id
    statuses = {t.signal.signal_id: t.status for t in week_6.history.signals}
    assert statuses[risk_id] is SignalStatus.ONGOING
    assert f"<strong>{risk_id}</strong>: Finance configuration may slip" in _section(week_6, "raid")


def test_a_failed_finance_call_keeps_risk_and_scope_signals_and_names_the_gap(
    config_dir: Path, tmp_path: Path
) -> None:
    runs = tmp_path / "runs"
    started = _run(config_dir, runs, _Factory(finance=LLMCallError("bad output")))

    stored = SqliteState(runs).stored_run("PRG-ERP", started.record.run_id)
    assert stored is not None
    ids = {tracked.signal.signal_id for tracked in stored.signals}
    second = f"SIG-005-{len(started.computed.signals) + 1:03d}"
    [candidate] = [s for s in started.signals if s.description.startswith("CR Candidate")]
    assert {second, candidate.signal_id} <= ids
    page = started.report_path.read_text(encoding="utf-8")
    start = page.index('id="agent-notices"')
    notices = page[start : page.index("</section>", start)]
    assert "Data-gap notice: missing analysis" in notices
    assert "<strong>Finance analysis</strong> (finance, finance_analyst): Failed" in notices


def test_a_turned_off_finance_source_makes_workstream_rag_cannot_assess(
    config_dir: Path, tmp_path: Path
) -> None:
    started = _run(
        config_dir, tmp_path / "runs", _Factory(), disabled=(SourceOperation.GET_FINANCE,)
    )
    raid = _section(started, "raid")

    assert "<strong>Workstream WS-FIN: Cannot assess</strong>: Data missing:" in raid
    assert "not computed: finance, evm." in raid
    assert "Workstream WS-FIN: Green" not in raid
    assert "<strong>Milestone MS-05: Amber</strong>: DEP-01 is Blocked" in raid


def test_the_request_reaches_every_analyst_in_its_markers_and_responding_signals_are_listed(
    config_dir: Path, tmp_path: Path
) -> None:
    plain = _Factory()
    _run(config_dir, tmp_path / "plain", plain)
    asked = _Factory()
    started = _run(config_dir, tmp_path / "asked", asked, request=REQUEST)

    marked = f"<dm-request>{REQUEST}</dm-request>"
    without, with_request = plain.requests(), asked.requests()
    assert set(with_request) == {
        AgentRole.RISK_ANALYST,
        AgentRole.FINANCE_ANALYST,
        AgentRole.SCOPE_ANALYST,
    }
    for role, request in with_request.items():
        prompt = request.user_prompt
        assert prompt.endswith(marked)
        assert prompt.rindex("<dm-request>") > prompt.rfind("</untrusted-data>")
        assert prompt == f"{without[role].user_prompt.rstrip()}\n\n{marked}"
        assert DM_REQUEST_RULE in request.system_prompt
        assert "dm-request" not in without[role].user_prompt
        assert DM_REQUEST_RULE not in without[role].system_prompt
    [candidate] = [s for s in started.signals if s.description.startswith("CR Candidate")]
    responding = f"Responds to the request: {_dep_01_code_signal(started)}, {candidate.signal_id}."
    assert responding in _section(started, "signals")
