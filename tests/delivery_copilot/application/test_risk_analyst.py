"""The Risk Analyst step asks with its prompt file and code-selected records (FR-12, NFR-7)."""

from __future__ import annotations

import json
import tomllib
from datetime import UTC, datetime
from pathlib import Path

import anyio
import pytest
from mcp import Client

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_copilot.adapters.source_mcp import McpSource
from delivery_copilot.agents.prompts import PROMPTS_DIR
from delivery_copilot.agents.untrusted_data import UNTRUSTED_DATA_RULE, with_untrusted_data_rule
from delivery_copilot.application.agent_steps import AgentInputs
from delivery_copilot.application.compute import discover_compute_steps
from delivery_copilot.application.risk_analyst import (
    build_risk_analyst_request,
    risk_analyst_step,
)
from delivery_copilot.domain.compute import ComputeInputs, run_compute
from delivery_copilot.domain.raid_assessment import RISK_PART
from delivery_copilot.domain.runs import RunRecord
from delivery_copilot.domain.untrusted_text import is_marked
from mcp_delivery_data.server import create_server

WEEK = 5
NOW = datetime(2026, 12, 1, 9, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def config() -> ProgramConfig:
    root = Path(__file__).resolve().parents[3]
    with (root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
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
        run_id="05-20261201T090000Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return AgentInputs(record=record, snapshot=snapshot, config=config, computed=computed)


def test_the_step_is_the_risk_part_for_the_risk_analyst() -> None:
    step = risk_analyst_step()
    assert (step.part, step.role) == (RISK_PART, AgentRole.RISK_ANALYST)
    assert step.build is build_risk_analyst_request


def test_the_request_uses_the_prompt_file_the_schema_and_the_role_with_its_skill(
    inputs: AgentInputs, config: ProgramConfig
) -> None:
    request = build_risk_analyst_request(inputs)

    assert request.role is AgentRole.RISK_ANALYST
    prompt = (PROMPTS_DIR / "risk_analyst.md").read_text(encoding="utf-8")
    assert request.system_prompt == with_untrusted_data_rule(prompt)
    assert request.system_prompt.endswith(UNTRUSTED_DATA_RULE)
    assert request.output_schema is RiskAnalystOutput
    assert config.model_roles.settings(request.role).skills == ("raid-rubric",)


def test_the_user_prompt_holds_only_selected_records_never_the_whole_snapshot(
    inputs: AgentInputs, config: ProgramConfig
) -> None:
    prompt = build_risk_analyst_request(inputs).user_prompt
    document = json.loads(prompt)

    all_items = {
        record.work_item_id  # type: ignore[attr-defined]  # work_items holds WorkItems
        for record in inputs.snapshot.datasets["work_items"].valid
    }
    sent = {item["work_item_id"] for item in document["work_items"]}
    assert 0 < len(sent) <= config.analyst_inputs.max_work_items < len(all_items)
    assert document["omitted"]["work_items"] >= 0
    assert {u["utterance_id"][:5] for u in document["utterances"]} == {f"TR-{WEEK:02d}"}
    for dataset in ("skus", "rate_card", "staffing", "people", "planned_value"):
        assert dataset not in document
    whole_week = sum(
        len(record.model_dump_json())
        for result in inputs.snapshot.datasets.values()
        for record in result.valid
    )
    assert len(prompt) * 4 < whole_week
    assert "DEP-01" in {d["dependency_id"] for d in document["dependencies"]}


def test_source_text_reaches_the_analyst_in_the_marked_untrusted_form(inputs: AgentInputs) -> None:
    sent = json.loads(build_risk_analyst_request(inputs).user_prompt)
    texts = [utterance["text"] for utterance in sent["utterances"]]
    texts += [item["title"] for item in sent["work_items"]]
    assert texts
    assert all(is_marked(text) for text in texts)
