"""The Follow-up Run use case: the I/O matrix of Story 6.2, on a stored demo week.

A Weekly Run of week 5 is made once with the fake analysts (``scripts/demo_fake_run.py``) and
copied for each test. The Follow-up runs through the real source, state, run store, verification
gate and page renderer; only the orchestrator is a fake (``scripts/demo_fake_followup.py``) that
calls the real SKU ranking tool, so every number comes from code.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import anyio
import pytest
from demo_fake_followup import LITERAL_CLAIM, FakeOrchestrator
from demo_fake_run import in_process_source, run_demo_week
from pydantic import BaseModel

from delivery_contracts.claim_revision import ClaimRevisionOutput, RevisedClaim
from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig, SourceConfig
from delivery_contracts.signals import FactCitation
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.config_toml import load_program_config
from delivery_copilot.adapters.followup_report_html import HtmlFollowupReportRenderer
from delivery_copilot.adapters.run_store_files import FileRunStore
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.agents.read_tools import find_utterances_tool
from delivery_copilot.application.agent_steps import AgentRunContext
from delivery_copilot.application.followup import (
    AnsweredFollowup,
    FollowupQuestion,
    ask_followup,
)
from delivery_copilot.bootstrap.tracing import build_tracer
from delivery_copilot.bootstrap.weekly_run import DEFAULT_CONFIG_DIR, finalise_weekly
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.errors import (
    InvalidRequestError,
    RunFolderExistsError,
    SourceChangedError,
    UnknownRunError,
)
from delivery_copilot.domain.tracing import TraceEvent, TraceKind
from delivery_copilot.domain.week_reads import UtteranceReadResult
from delivery_copilot.ports.llm import LLMCallError, LLMPort, LLMRequest, LLMTurnLimitError
from delivery_copilot.ports.source import SourcePort
from delivery_copilot.ports.trace import TracePort

STARTED = datetime(2026, 12, 2, 9, 0, tzinfo=UTC)
QUESTION = "Which 20% of SKUs block 80% of UAT scenarios?"


class _Clock:
    """Each reading one second later, so each Follow-up gets its own ID."""

    def __init__(self, start: datetime = STARTED) -> None:
        self.current = start

    def now(self) -> datetime:
        self.current += timedelta(seconds=1)
        return self.current


@dataclass(frozen=True)
class _Stored:
    runs: Path
    run_id: str
    config_dir: Path


@pytest.fixture(scope="module")
def stored_week(tmp_path_factory: pytest.TempPathFactory) -> _Stored:
    runs = tmp_path_factory.mktemp("stored") / "runs"
    config_dir = DEFAULT_CONFIG_DIR
    started = run_demo_week(
        week=5, runs_dir=runs, config_dir=config_dir, clock=_Clock(STARTED - timedelta(hours=1))
    )
    return _Stored(runs, started.record.run_id, config_dir)


@pytest.fixture
def week(stored_week: _Stored, tmp_path: Path) -> _Stored:
    runs = tmp_path / "runs"
    shutil.copytree(stored_week.runs, runs)
    return _Stored(runs, stored_week.run_id, stored_week.config_dir)


def _hashes(folder: Path) -> dict[str, str]:
    return {
        str(path.relative_to(folder)): hashlib.sha256(path.read_bytes()).hexdigest()
        for path in sorted(folder.rglob("*"))
        if path.is_file()
    }


@dataclass
class _Ask:
    week: _Stored
    orchestrator: FakeOrchestrator
    tracer_factory: Callable[[str], TracePort] | None = None
    source_factory: Callable[[SourceConfig], SourcePort] = in_process_source

    def __call__(self, question: str = QUESTION, run_id: str | None = None) -> AnsweredFollowup:
        config: ProgramConfig = load_program_config(self.week.config_dir, "PRG-ERP")

        def llm_factory(context: AgentRunContext) -> LLMPort:
            self.orchestrator.tracer = context.tracer
            return self.orchestrator

        async def ask() -> AnsweredFollowup:
            return await ask_followup(
                FollowupQuestion("PRG-ERP", run_id or self.week.run_id, question),
                config=config,
                source_factory=self.source_factory,
                state=SqliteState(self.week.runs),
                run_store=FileRunStore(self.week.runs),
                clock=_Clock(),
                tracer_factory=self.tracer_factory or (lambda fid: build_tracer(fid, env={})),
                renderer=HtmlFollowupReportRenderer(),
                llm_factory=llm_factory,
            )

        return anyio.run(ask)


def _state(week: _Stored) -> SqliteState:
    return SqliteState(week.runs)


def _run_folder(week: _Stored) -> Path:
    return week.runs / "PRG-ERP" / week.run_id


# --- review run ---


def test_a_followup_on_a_run_in_review_is_answered_recorded_and_written(week: _Stored) -> None:
    review_before = _hashes(_run_folder(week) / "review")
    orchestrator = FakeOrchestrator()
    answered = _Ask(week, orchestrator)()

    followup = answered.followup
    assert answered.answered
    assert followup.followup_id == "fu-20261202T090001Z"
    assert followup.run_status == "review"
    assert followup.question == QUESTION
    assert followup.status is AgentPartStatus.COMPLETED
    assert followup.unverified == ()
    # Only the orchestrator was called: no analyst, no Weekly Run step.
    assert [r.role for r in orchestrator.requests] == [AgentRole.FOLLOWUP_ORCHESTRATOR]
    [request] = orchestrator.requests
    assert [s.name for s in request.subagents] == ["transcript-reader", "work-item-reader"]
    assert request.user_prompt.endswith(f"<dm-request>{QUESTION}</dm-request>")
    assert request.max_budget_usd == Decimal(5)
    # The CLI text shows values filled in by code, no fact token.
    assert "[[fact:" not in answered.answer_text
    assert answered.answer_text.startswith("1. 8 of 40 SKUs (SKU-")
    # The page and the record are in the Follow-up's own folder.
    folder = _run_folder(week) / "followups" / followup.followup_id
    assert answered.report_path == folder / "followup-report.html"
    page = answered.report_path.read_text(encoding="utf-8")
    assert "Synthetic data, fictional company" in page
    assert '<a href="#fact-pareto_sku_count.program">8</a>' in page
    assert '<a href="../../review/run-report.html">' in page
    assert '<a href="../../final/run-report.html">' in page
    saved = json.loads((folder / "followup.json").read_text())
    assert saved["followup"]["followup_id"] == followup.followup_id
    # State holds question, answer and the new facts against the run; the run is unchanged.
    state = _state(week)
    assert state.followups("PRG-ERP", week.run_id) == (followup,)
    added = state.followup_facts("PRG-ERP", week.run_id)
    assert "pareto_sku_count.program" in {fact.fact_id for fact in added}
    assert followup.new_fact_ids == tuple(fact.fact_id for fact in added)
    stored = state.stored_run("PRG-ERP", week.run_id)
    assert stored is not None
    assert not {fact.fact_id for fact in stored.facts} & set(followup.new_fact_ids)
    assert _hashes(_run_folder(week) / "review") == review_before
    assert followup.agent_budget is not None
    assert followup.agent_budget.calls == 1


def test_a_second_followup_reuses_the_facts_the_first_one_added(week: _Stored) -> None:
    first = _Ask(week, FakeOrchestrator())().followup
    answered = _shifted(_Ask(week, FakeOrchestrator()))
    assert answered.followup.new_fact_ids == ()
    assert [f.followup_id for f in _state(week).followups("PRG-ERP", week.run_id)] == [
        first.followup_id,
        answered.followup.followup_id,
    ]


def _shifted(ask: _Ask) -> AnsweredFollowup:
    """Ask again a minute later, so the Follow-up ID differs from the first one."""
    original = _Clock.now

    def later(self: _Clock) -> datetime:
        return original(self) + timedelta(minutes=1)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(_Clock, "now", later)
        return ask()


# --- final run ---


def test_a_followup_on_a_final_run_leaves_final_unchanged(week: _Stored) -> None:
    finalise_weekly(run_id=week.run_id, runs_dir=week.runs, clock=_Clock())
    final = _run_folder(week) / "final"
    before = _hashes(final)
    answered = _shifted(_Ask(week, FakeOrchestrator()))
    assert answered.followup.run_status == "final"
    assert _hashes(final) == before
    assert answered.report_path.parent.parent == _run_folder(week) / "followups"
    assert '<a href="../../final/run-report.html">' in answered.report_path.read_text()
    [recorded] = _state(week).followups("PRG-ERP", week.run_id)
    assert recorded.folder == f"followups/{answered.followup.followup_id}"
    assert recorded.run_status == "final"


# --- a Claim that fails the gate ---


def test_a_claim_that_keeps_failing_is_revised_twice_then_kept_unverified(week: _Stored) -> None:
    orchestrator = FakeOrchestrator(literal_claim=True)
    answered = _Ask(week, orchestrator)()
    followup = answered.followup
    assert followup.answered
    assert followup.revisions == 2
    # Revisions are rebuilt from the inputs: they list the facts the first call registered.
    assert "pareto_sku_count.program" not in orchestrator.requests[0].user_prompt
    assert "pareto_sku_count.program" in orchestrator.requests[1].user_prompt
    roles_and_schemas = [r.output_schema.__name__ for r in orchestrator.requests]
    assert roles_and_schemas == ["FollowupAnswer", "ClaimRevisionOutput", "ClaimRevisionOutput"]
    assert all(r.subagents for r in orchestrator.requests)  # revisions keep the readers
    [unverified] = followup.unverified
    assert unverified.location == "claims[2]"
    assert "no_literal_numbers" in unverified.reason
    assert followup.answer is not None
    assert followup.answer.claims[2].text == LITERAL_CLAIM  # kept, never dropped
    assert f"Unverified: {unverified.reason}" in answered.answer_text
    entries = _state(week).error_log("PRG-ERP", followup.followup_id)
    assert [e.error_type for e in entries] == [ErrorType.NUMBER_MISMATCH] * 3
    assert all("claims[2]" in e.detail for e in entries)
    page = answered.report_path.read_text(encoding="utf-8")
    assert "Unverified: no_literal_numbers" in page
    assert "attempt 3" in page


def test_a_revised_claim_that_passes_is_verified(week: _Stored) -> None:
    fixed = ClaimRevisionOutput(
        claims=(
            RevisedClaim(
                location="claims[2]",
                text="The top SKU blocks the most scenarios",
                citations=(FactCitation(fact_id="sku_count.program"),),
            ),
        )
    )
    answered = _Ask(week, FakeOrchestrator(literal_claim=True, revisions=(fixed,)))()
    assert answered.followup.revisions == 1
    assert answered.followup.unverified == ()


# --- the read tools during the call ---


class _ReadingOrchestrator(FakeOrchestrator):
    """Reads the week's utterances through the read tool before it answers."""

    read: dict[str, Any] | None = None

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        if self.read is None:
            self.read = await find_utterances_tool.handler({})
        return await super().call(request)


def test_the_read_tools_read_the_week_during_the_call_capped_by_the_config(
    week: _Stored,
) -> None:
    orchestrator = _ReadingOrchestrator()
    assert _Ask(week, orchestrator)().answered
    assert orchestrator.read is not None
    assert "is_error" not in orchestrator.read
    [content] = orchestrator.read["content"]
    result = UtteranceReadResult.model_validate_json(content["text"])
    limit = load_program_config(week.config_dir, "PRG-ERP").analyst_inputs.max_utterances
    assert result.matched > limit
    assert len(result.utterances) == limit
    assert result.left_out == result.matched - limit


# --- model failures and the cap ---


@pytest.mark.parametrize(
    ("error", "status", "error_type"),
    [
        (LLMCallError("boom", detail="exit code 1"), AgentPartStatus.FAILED, "agent_call_failed"),
        (LLMTurnLimitError("turns"), AgentPartStatus.TURN_LIMIT, "turn_limit_reached"),
    ],
)
def test_a_failed_call_records_a_followup_without_claims(
    week: _Stored, error: Exception, status: AgentPartStatus, error_type: str
) -> None:
    answered = _Ask(week, FakeOrchestrator(error=error))()
    followup = answered.followup
    assert not answered.answered
    assert followup.status is status
    assert followup.answer is None
    assert answered.answer_text.startswith("No answer: ")
    [entry] = _state(week).error_log("PRG-ERP", followup.followup_id)
    assert entry.error_type.value == error_type
    assert _state(week).followups("PRG-ERP", week.run_id) == (followup,)
    assert "No answer" in answered.report_path.read_text()


def test_at_the_spend_cap_no_call_is_made(week: _Stored) -> None:
    def spent(followup_id: str) -> TracePort:
        tracer = build_tracer(followup_id, env={})
        tracer.record(
            TraceEvent(
                kind=TraceKind.AGENT_CALL, name="earlier", role="earlier", cost_usd=Decimal(5)
            )
        )
        return tracer

    orchestrator = FakeOrchestrator()
    answered = _Ask(week, orchestrator, tracer_factory=spent)()
    assert orchestrator.requests == []
    assert answered.followup.status is AgentPartStatus.NOT_RUN
    [entry] = _state(week).error_log("PRG-ERP", answered.followup.followup_id)
    assert entry.error_type is ErrorType.BUDGET_EXHAUSTED


# --- refusals: nothing is written ---


def _nothing_written(week: _Stored, before: dict[str, str]) -> None:
    assert _hashes(_run_folder(week)) == before
    assert _state(week).followups("PRG-ERP", week.run_id) == ()


def test_an_unknown_run_is_refused(week: _Stored) -> None:
    before = _hashes(_run_folder(week))
    with pytest.raises(UnknownRunError, match=r"run 05-20990101T000000Z is not recorded"):
        _Ask(week, FakeOrchestrator())(run_id="05-20990101T000000Z")
    _nothing_written(week, before)


@pytest.mark.parametrize("question", ["", "   ", "\n"])
def test_a_blank_question_is_refused(week: _Stored, question: str) -> None:
    before = _hashes(_run_folder(week))
    orchestrator = FakeOrchestrator()
    with pytest.raises(InvalidRequestError, match="blank"):
        _Ask(week, orchestrator)(question)
    assert orchestrator.requests == []
    _nothing_written(week, before)


def test_a_changed_source_is_refused(week: _Stored) -> None:
    before = _hashes(_run_folder(week))

    def without_transcripts(config: SourceConfig) -> SourcePort:
        changed = config.model_copy(
            update={"disabled_operations": (SourceOperation.GET_TRANSCRIPTS,)}
        )
        return in_process_source(changed)

    orchestrator = FakeOrchestrator()
    with pytest.raises(SourceChangedError, match=week.run_id):
        _Ask(week, orchestrator, source_factory=without_transcripts)()
    assert orchestrator.requests == []
    _nothing_written(week, before)


def test_a_second_ask_in_the_same_second_is_refused_before_any_model_call(week: _Stored) -> None:
    first = _Ask(week, FakeOrchestrator())()
    second = FakeOrchestrator()
    with pytest.raises(RunFolderExistsError, match=first.followup.followup_id):
        _Ask(week, second)()  # its clock gives the same second, so the same Follow-up ID
    assert second.requests == []
    assert _state(week).followups("PRG-ERP", week.run_id) == (first.followup,)
