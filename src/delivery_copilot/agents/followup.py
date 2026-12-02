"""The Follow-up orchestrator's request and its two reader subagents (Story 6.2, AD-15).

The orchestrator's system prompt is ``prompts/followup_orchestrator.md`` with the shared
untrusted-data rule; its task text is the week's facts and Signals as one JSON document and
the DM's question in its markers (:func:`render_followup_inputs`). It asks for a
:class:`FollowupAnswer` in the ``followup_orchestrator`` role and offers two SDK subagents,
the Transcript reader and the Work Item reader, whose prompts are files too. Their model,
effort, tools and turn limit come from the Program config, under the same names.
"""

from __future__ import annotations

from typing import Final

from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.model_roles import TRANSCRIPT_READER, WORK_ITEM_READER, AgentRole
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.ports.llm import LLMRequest, Subagent

FOLLOWUP_PROMPT: Final = "followup_orchestrator"
TRANSCRIPT_READER_PROMPT: Final = "followup_transcript_reader"
WORK_ITEM_READER_PROMPT: Final = "followup_work_item_reader"


def followup_subagents() -> tuple[Subagent, ...]:
    """Return the orchestrator's subagents: the Transcript reader and the Work Item reader."""
    return (
        Subagent(
            name=TRANSCRIPT_READER,
            description="Finds what was said in the week's meetings (utterances with their "
            "IDs and Speaker IDs) for one specific part of the DM's question.",
            prompt=with_untrusted_data_rule(load_prompt(TRANSCRIPT_READER_PROMPT)),
        ),
        Subagent(
            name=WORK_ITEM_READER,
            description="Finds the week's Work Items, and the Work Items linked to a "
            "Dependency, for one specific part of the DM's question.",
            prompt=with_untrusted_data_rule(load_prompt(WORK_ITEM_READER_PROMPT)),
        ),
    )


def build_followup_request(task: str) -> LLMRequest[FollowupAnswer]:
    """Return the orchestrator's request for ``task``: the inputs and the marked question."""
    return LLMRequest(
        role=AgentRole.FOLLOWUP_ORCHESTRATOR,
        system_prompt=with_untrusted_data_rule(load_prompt(FOLLOWUP_PROMPT)),
        user_prompt=task,
        output_schema=FollowupAnswer,
        subagents=followup_subagents(),
    )
