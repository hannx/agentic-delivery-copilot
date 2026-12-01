"""The Risk Analyst step of the Weekly Run (FR-12, NFR-7, AD-15).

The step's request is the prompt file's text, ending with the shared untrusted-data rule
(Story 3.4), as system prompt and the records code selected
for this week as one JSON document; its role applies the ``raid-rubric`` Skill (Program
config). Its output lands in the run's agent summary under the part ``risk``, where the RAID
section scores it with code.
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.raid import RiskAnalystOutput
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.application.agent_steps import AgentInputs, AgentStep
from delivery_copilot.domain.raid_assessment import RISK_PART
from delivery_copilot.domain.risk_analyst_inputs import (
    render_risk_analyst_inputs,
    select_risk_analyst_inputs,
)
from delivery_copilot.ports.llm import LLMRequest

RISK_ANALYST_PROMPT: Final = "risk_analyst"


def build_risk_analyst_request(inputs: AgentInputs) -> LLMRequest[RiskAnalystOutput]:
    """Return the Risk Analyst's request: its prompt file and this week's selected records."""
    selected = select_risk_analyst_inputs(inputs.snapshot, inputs.config, inputs.computed)
    return LLMRequest(
        role=AgentRole.RISK_ANALYST,
        system_prompt=with_untrusted_data_rule(load_prompt(RISK_ANALYST_PROMPT)),
        user_prompt=render_risk_analyst_inputs(selected),
        output_schema=RiskAnalystOutput,
    )


def risk_analyst_step() -> AgentStep:
    """Return the Risk Analyst as an agent step of the Weekly Run."""
    return AgentStep(part=RISK_PART, role=AgentRole.RISK_ANALYST, build=build_risk_analyst_request)
