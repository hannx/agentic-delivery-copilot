"""The cover message writer: the Pack writer's third call drafts the note (Story 5.4, FR-21).

The Pack writer role is called once more through LLMPort, with the ``cover_message`` prompt
file ending with the untrusted-data rule and its own spend cap, on inputs built by code from
the drafted pack (:func:`render_cover_message_inputs`). It returns three bullets; code adds
the statuses, writes the plain text, lists the open items and checks that the note's
figures and statuses are the Executive summary slide's (:func:`assemble_cover_message`).
"""

from __future__ import annotations

from decimal import Decimal
from typing import Final

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.steerco_pack import SteercoPack
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.domain.cover_message import CoverMessage, assemble_cover_message
from delivery_copilot.domain.cover_message_inputs import render_cover_message_inputs
from delivery_copilot.domain.pack_draft import PackDraft
from delivery_copilot.domain.pack_writer_inputs import PackWriterInputs
from delivery_copilot.ports.llm import LLMPort, LLMRequest

COVER_MESSAGE_PROMPT: Final = "cover_message"


def build_cover_message_request(
    inputs: PackWriterInputs, pack: SteercoPack, *, max_budget_usd: Decimal | None = None
) -> LLMRequest[CoverMessageOutput]:
    """Return the cover message call's request, drafted from ``pack``."""
    return LLMRequest(
        role=AgentRole.PACK_WRITER,
        system_prompt=with_untrusted_data_rule(load_prompt(COVER_MESSAGE_PROMPT)),
        user_prompt=render_cover_message_inputs(inputs, pack),
        output_schema=CoverMessageOutput,
        max_budget_usd=max_budget_usd,
    )


async def write_cover_message(
    llm: LLMPort,
    inputs: PackWriterInputs,
    draft: PackDraft,
    *,
    max_budget_usd: Decimal | None = None,
) -> CoverMessage:
    """Draft the cover message of ``draft`` and assemble it.

    Args:
        llm: The model port.
        inputs: What the pack was drafted from.
        draft: The Pack writer's draft.
        max_budget_usd: The call's spend cap; None for no cap.

    Raises:
        LLMError: If the call fails; the caller decides what to do.
    """
    request = build_cover_message_request(inputs, draft.pack, max_budget_usd=max_budget_usd)
    bullets = await llm.call(request)
    return assemble_cover_message(bullets, inputs, draft.pack.executive_summary)
