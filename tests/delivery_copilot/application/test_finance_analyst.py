"""The Finance Analyst step asks with its prompt file and code-selected records (FR-13-15)."""

from __future__ import annotations

import json
import re
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import anyio
import pytest
from mcp import Client

from delivery_contracts.answer_key import AnswerKey, DataDefectType
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.agents.prompts import PROMPTS_DIR
from delivery_copilot.agents.untrusted_data import UNTRUSTED_DATA_RULE, with_untrusted_data_rule
from delivery_copilot.application.agent_steps import AgentInputs
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.application.finance_analyst import (
    build_finance_analyst_request,
    check_finance_analyst_output,
    finance_analyst_step,
)
from delivery_copilot.domain.compute import ComputeInputs, run_compute
from delivery_copilot.domain.finance_analyst_review import FINANCE_PART
from delivery_copilot.domain.runs import RunRecord
from mcp_delivery_data.server import create_server

WEEK = 8
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def config() -> ProgramConfig:
    with (ROOT / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


@pytest.fixture(scope="module")
def inputs(config: ProgramConfig) -> AgentInputs:
    server = create_server()
    source = McpSource(lambda: Client(server), timeout_seconds=30)
    snapshot = anyio.run(source.load_week, "PRG-ERP", WEEK)
    computed = run_compute(
        ComputeInputs(snapshot=snapshot, config=config), discover_compute_steps()
    )
    record = RunRecord.from_snapshot(
        run_id="08-20261201T090000Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return AgentInputs(record=record, snapshot=snapshot, config=config, computed=computed)


def _wrong_work_item() -> str:
    key = AnswerKey.model_validate_json(
        (ROOT / "evals" / "answer_keys" / "42" / "answer_key.json").read_text(encoding="utf-8")
    )
    [defect] = [
        d
        for week in key.weeks
        if week.week == WEEK
        for d in week.data_defects
        if d.defect_type is DataDefectType.HOURS_ON_WRONG_WORK_ITEM and d.detection_week == WEEK
    ]
    [work_item_id] = defect.work_item_ids
    return work_item_id


def test_the_step_is_the_checked_finance_part_for_the_finance_analyst() -> None:
    step = finance_analyst_step()
    assert (step.part, step.role) == (FINANCE_PART, AgentRole.FINANCE_ANALYST)
    assert step.build is build_finance_analyst_request
    assert step.checks is check_finance_analyst_output


def test_the_request_uses_the_prompt_file_the_schema_and_the_role_with_its_tool(
    inputs: AgentInputs, config: ProgramConfig
) -> None:
    request = build_finance_analyst_request(inputs)

    assert request.role is AgentRole.FINANCE_ANALYST
    prompt = (PROMPTS_DIR / "finance_analyst.md").read_text(encoding="utf-8")
    assert request.system_prompt == with_untrusted_data_rule(prompt)
    assert request.system_prompt.endswith(UNTRUSTED_DATA_RULE)
    assert request.output_schema is FinanceAnalystOutput
    assert config.model_roles.settings(request.role).allowed_tools == ("hours_by_work_item",)


def test_the_user_prompt_holds_the_wrong_work_item_timesheet_and_no_person_id(
    inputs: AgentInputs,
) -> None:
    prompt = build_finance_analyst_request(inputs).user_prompt
    document = json.loads(prompt)

    assert document["week"] == WEEK
    entries = [e["work_item_id"] for sheet in document["timesheets"] for e in sheet["entries"]]
    assert _wrong_work_item() in entries
    for sheet in document["timesheets"]:
        assert set(sheet) == {"role", "staffed_workstream_ids", "entries"}
    assert "margin_vs_plan.program" in {fact["fact_id"] for fact in document["facts"]}
    assert document["contingency_drawdowns"]
    assert not re.search(r"\bP-\d+\b", prompt)  # no person ID
    for dataset in ("staffing", "people", "rate_card", "utterances", "work_items"):
        assert dataset not in document


def test_the_checks_run_on_the_runs_registry(inputs: AgentInputs) -> None:
    results = check_finance_analyst_output(inputs, FinanceAnalystOutput())
    assert [result.passed for result in results] == [True, True]
    with pytest.raises(TypeError, match="FinanceAnalystOutput"):
        check_finance_analyst_output(inputs, RiskAnalystOutput())
