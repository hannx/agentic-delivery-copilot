"""The Scope Analyst step of the Weekly Run (FR-16, NFR-7, AD-15).

The step's request is the prompt file's text, ending with the shared untrusted-data rule
(Story 3.4), as system prompt and the records code selected for this week (the reopened
Work Items, the Work Items named in this week's meetings, the utterances and the approved
Change Requests) as one JSON document. Its output lands in the run's agent summary under
the part ``scope``, where the scope section turns it into CR Candidates with code.
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.application.agent_steps import AgentInputs, AgentStep
from delivery_copilot.domain.scope_analyst_inputs import (
    render_scope_analyst_inputs,
    select_scope_analyst_inputs,
)
from delivery_copilot.domain.scope_assessment import SCOPE_PART
from delivery_copilot.ports.llm import LLMRequest

SCOPE_ANALYST_PROMPT: Final = "scope_analyst"


def build_scope_analyst_request(inputs: AgentInputs) -> LLMRequest[ScopeAnalystOutput]:
    """Return the Scope Analyst's request: its prompt file and this week's selected records."""
    selected = select_scope_analyst_inputs(inputs.snapshot, inputs.config)
    return LLMRequest(
        role=AgentRole.SCOPE_ANALYST,
        system_prompt=with_untrusted_data_rule(load_prompt(SCOPE_ANALYST_PROMPT)),
        user_prompt=render_scope_analyst_inputs(selected),
        output_schema=ScopeAnalystOutput,
    )


def scope_analyst_step() -> AgentStep:
    """Return the Scope Analyst as an agent step of the Weekly Run."""
    return AgentStep(
        part=SCOPE_PART, role=AgentRole.SCOPE_ANALYST, build=build_scope_analyst_request
    )
