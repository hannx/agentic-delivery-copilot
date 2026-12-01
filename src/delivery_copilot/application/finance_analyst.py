"""The Finance Analyst step of the Weekly Run (FR-13 to FR-15, NFR-7, AD-15).

The step's request is the prompt file's text, ending with the shared untrusted-data rule, as
system prompt and the records code selected for this week as one JSON document; its role may
call the ``hours_by_work_item`` query tool (Program config). After the call, code checks that
the output wrote no number of its own and cited only facts in the run's Fact Registry; its
output lands in the run's agent summary under the part ``finance``.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Final

from pydantic import BaseModel

from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.application.agent_steps import AgentInputs, AgentStep
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.finance_analyst_inputs import (
    render_finance_analyst_inputs,
    select_finance_analyst_inputs,
)
from delivery_copilot.domain.finance_analyst_review import FINANCE_PART, check_finance_output
from delivery_copilot.domain.number_checks import record_ids
from delivery_copilot.ports.llm import LLMRequest

FINANCE_ANALYST_PROMPT: Final = "finance_analyst"


def build_finance_analyst_request(inputs: AgentInputs) -> LLMRequest[FinanceAnalystOutput]:
    """Return the Finance Analyst's request: its prompt file and this week's selected records."""
    selected = select_finance_analyst_inputs(inputs.snapshot, inputs.config, inputs.computed)
    return LLMRequest(
        role=AgentRole.FINANCE_ANALYST,
        system_prompt=with_untrusted_data_rule(load_prompt(FINANCE_ANALYST_PROMPT)),
        user_prompt=render_finance_analyst_inputs(selected),
        output_schema=FinanceAnalystOutput,
    )


def check_finance_analyst_output(inputs: AgentInputs, output: BaseModel) -> Sequence[CheckResult]:
    """Run the number checks on the Finance Analyst's output against the run's facts.

    Raises:
        TypeError: If ``output`` is not a Finance Analyst output (the schema guarantees it).
    """
    if not isinstance(output, FinanceAnalystOutput):
        msg = f"expected a FinanceAnalystOutput, got {type(output).__name__}"
        raise TypeError(msg)
    computed = inputs.computed
    known_ids = record_ids(inputs.snapshot, computed.signals)
    return check_finance_output(computed.registry, output, known_ids=known_ids)


def finance_analyst_step() -> AgentStep:
    """Return the Finance Analyst as a checked agent step of the Weekly Run."""
    return AgentStep(
        part=FINANCE_PART,
        role=AgentRole.FINANCE_ANALYST,
        build=build_finance_analyst_request,
        checks=check_finance_analyst_output,
    )
