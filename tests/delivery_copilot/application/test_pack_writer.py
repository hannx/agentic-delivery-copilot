"""The Pack writer drafts the core first, then the rest, through LLMPort (Story 5.3)."""

from __future__ import annotations

import json
import logging
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

import anyio
import pytest
from pydantic import BaseModel, ValidationError
from sample_pack_draft import (
    sample_core_output,
    sample_inputs,
    sample_previous_actions,
    sample_rest_output,
)

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.adapters.llm_fake import FakeLLM
from delivery_copilot.adapters.state_sqlite import SqliteState
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import UNTRUSTED_DATA_RULE
from delivery_copilot.application.pack_writer import (
    PACK_WRITER_PROMPT,
    build_pack_core_request,
    build_pack_rest_request,
    previous_pack_actions,
    write_steerco_pack,
)
from delivery_copilot.domain.history import RunHistory
from delivery_copilot.domain.pack_draft import (
    BENEFITS_TITLE_PLACEHOLDER,
    BUDGET_TITLE_PLACEHOLDER,
    PackDraft,
    SlideKey,
)
from delivery_copilot.domain.pack_writer_inputs import PackPart, render_pack_writer_inputs
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.ports.llm import LLMCallError, ReplayMissError

CAP = Decimal("1.50")


def _llm(*outputs: BaseModel | BaseException) -> FakeLLM:
    return FakeLLM({AgentRole.PACK_WRITER: list(outputs)})


def _write(llm: FakeLLM, *, core_only: bool = False) -> PackDraft:
    async def write() -> PackDraft:
        return await write_steerco_pack(
            llm, sample_inputs(), core_only=core_only, max_budget_usd=CAP
        )

    return anyio.run(write)


# --- requests ---


def test_the_core_request_uses_the_role_prompt_file_and_rule_and_the_core_inputs() -> None:
    request = build_pack_core_request(sample_inputs(), max_budget_usd=CAP)
    assert request.role is AgentRole.PACK_WRITER
    assert PACK_WRITER_PROMPT == "pack_writer"
    assert request.system_prompt.startswith(load_prompt("pack_writer").rstrip())
    assert request.system_prompt.endswith(UNTRUSTED_DATA_RULE)
    assert request.user_prompt == render_pack_writer_inputs(sample_inputs(), PackPart.CORE)
    assert request.output_schema is PackCoreOutput
    assert request.max_budget_usd == CAP


def test_the_rest_request_carries_the_core() -> None:
    core = sample_core_output()
    request = build_pack_rest_request(sample_inputs(), core)
    assert request.role is AgentRole.PACK_WRITER
    assert request.system_prompt.endswith(UNTRUSTED_DATA_RULE)
    assert request.output_schema is PackRestOutput
    assert json.loads(request.user_prompt)["core"] == core.model_dump(mode="json")
    assert request.max_budget_usd is None


def test_the_request_holds_only_client_safe_facts_and_non_dismissed_items() -> None:
    document = json.loads(build_pack_core_request(sample_inputs()).user_prompt)
    assert all(fact["fact_id"].split(".")[0] != "eac" for fact in document["facts"])
    assert "SIG-005-003" not in json.dumps(document["review_items"])
    assert "SIG-005-003" not in json.dumps(document["signals"])


# --- the draft ---


def test_the_core_call_goes_first_then_the_rest() -> None:
    llm = _llm(sample_core_output(), sample_rest_output())
    draft = _write(llm)
    assert [request.output_schema for request in llm.requests] == [PackCoreOutput, PackRestOutput]
    assert [request.max_budget_usd for request in llm.requests] == [Decimal("0.75")] * 2
    rest_input = json.loads(llm.requests[1].user_prompt)
    assert rest_input["core"] == sample_core_output().model_dump(mode="json")
    pack = draft.pack
    assert pack.executive_summary.title == sample_core_output().executive_summary.title
    assert pack.budget == sample_rest_output().budget
    assert pack.previous_actions == sample_previous_actions()
    assert pack.benefits.title == BENEFITS_TITLE_PLACEHOLDER
    assert draft.fact_check.passed
    assert draft.cut_slides == ()
    assert len(draft.open_items) == 4


def test_core_only_makes_one_call_and_placeholders_for_the_rest() -> None:
    llm = _llm(sample_core_output())
    draft = _write(llm, core_only=True)
    assert len(llm.requests) == 1
    assert draft.pack.budget.title == BUDGET_TITLE_PLACEHOLDER
    assert draft.cut_slides == (SlideKey.BUDGET, SlideKey.ACTIONS, SlideKey.APPENDIX)


def test_a_failing_rest_call_keeps_the_core_and_logs_a_warning(
    caplog: pytest.LogCaptureFixture,
) -> None:
    llm = _llm(sample_core_output(), LLMCallError("schema mismatch"))
    with caplog.at_level(logging.WARNING):
        draft = _write(llm)
    assert len(llm.requests) == 2
    assert draft.pack.decisions == sample_core_output().decisions
    assert draft.cut_slides == (SlideKey.BUDGET, SlideKey.ACTIONS, SlideKey.APPENDIX)
    assert any("rest" in record.getMessage() for record in caplog.records)


def test_without_a_cap_neither_call_has_one() -> None:
    llm = _llm(sample_core_output(), sample_rest_output())

    async def write() -> PackDraft:
        return await write_steerco_pack(llm, sample_inputs())

    anyio.run(write)
    assert [request.max_budget_usd for request in llm.requests] == [None, None]


def test_a_replay_miss_on_the_rest_call_propagates() -> None:
    llm = _llm(sample_core_output(), ReplayMissError(AgentRole.PACK_WRITER, "key"))
    with pytest.raises(ReplayMissError):
        _write(llm)


def test_a_failing_core_call_propagates() -> None:
    llm = _llm(LLMCallError("down"))
    with pytest.raises(LLMCallError):
        _write(llm)
    assert len(llm.requests) == 1


def test_a_core_output_with_a_missing_detail_note_is_refused() -> None:
    raw = sample_core_output().model_dump(mode="json")
    raw["notes"]["decision_details"] = raw["notes"]["decision_details"][:1]
    with pytest.raises(ValidationError, match="one detail note per decision"):
        PackCoreOutput.model_validate(raw)


# --- previous actions from state ---


def _record(week: int) -> RunRecord:
    return RunRecord(
        run_id=f"{week:02d}-20261127T090507Z",
        program_id="PRG-ERP",
        week=week,
        request=None,
        created_at=datetime(2026, 11, 27, 9, tzinfo=UTC),
        datasets=(),
        gaps=(),
        source=SourceConfig(module="mcp_delivery_data.server"),
        config_sha256="0" * 64,
    )


def test_previous_actions_are_empty_in_week_one(tmp_path: Path) -> None:
    assert previous_pack_actions(SqliteState(tmp_path), "PRG-ERP", 1) == ()


def test_previous_actions_come_from_the_last_final_pack_in_order(tmp_path: Path) -> None:
    state = SqliteState(tmp_path)
    week_4 = _record(4)
    state.record_run(week_4, RunHistory(previous=None, signals=()), ())
    actions = (
        PreviousAction(description="Confirm the cutover weekend", due_date=date(2026, 11, 20)),
        PreviousAction(description="Sign off the rules", due_date=date(2026, 11, 25), done=True),
    )
    state.record_pack_actions(week_4, actions)
    assert previous_pack_actions(state, "PRG-ERP", 5) == ()  # week 4 is not final yet
    state.record_finalisation(week_4, datetime(2026, 11, 28, tzinfo=UTC))
    assert previous_pack_actions(state, "PRG-ERP", 5) == actions
