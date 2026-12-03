"""The Pack writer: drafts the SteerCo Pack's slides by the SteerCo guideline (FR-19, FR-22).

The Pack writer role (Opus, with the ``steerco-guideline`` Skill from the Program config)
is called through LLMPort twice, each with the ``pack_writer`` prompt file ending with the
untrusted-data rule, and each with half the spend cap. The core call runs first and alone
makes a complete draft (stop rule, PRD §6.0); the rest call receives the core so the story
stays consistent. If the rest call fails, or ``core_only`` skips it, the non-core slides
become placeholders listed as open items and the pack still renders. Code assembles the
pack, adds the previous actions from state and the Benefits placeholder, and computes the
open items and the fact-token check.
"""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Final

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.pack_writer import PackCoreOutput, PackRestOutput
from delivery_contracts.steerco_pack import PreviousAction
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.domain.pack_draft import PackDraft, assemble_pack_draft
from delivery_copilot.domain.pack_writer_inputs import (
    PackPart,
    PackWriterInputs,
    render_pack_writer_inputs,
)
from delivery_copilot.ports.llm import LLMCallError, LLMPort, LLMRequest
from delivery_copilot.ports.state import PackActionsStatePort

PACK_WRITER_PROMPT: Final = "pack_writer"
CALLS: Final = 2
"""The Pack writer's two calls share the spend cap equally."""

logger = logging.getLogger(__name__)


def _system_prompt() -> str:
    return with_untrusted_data_rule(load_prompt(PACK_WRITER_PROMPT))


def build_pack_core_request(
    inputs: PackWriterInputs, *, max_budget_usd: Decimal | None = None
) -> LLMRequest[PackCoreOutput]:
    """Return the first call's request: the core slides and their notes."""
    return LLMRequest(
        role=AgentRole.PACK_WRITER,
        system_prompt=_system_prompt(),
        user_prompt=render_pack_writer_inputs(inputs, PackPart.CORE),
        output_schema=PackCoreOutput,
        max_budget_usd=max_budget_usd,
    )


def build_pack_rest_request(
    inputs: PackWriterInputs, core: PackCoreOutput, *, max_budget_usd: Decimal | None = None
) -> LLMRequest[PackRestOutput]:
    """Return the second call's request: Budget, Actions and Appendix, given the core."""
    return LLMRequest(
        role=AgentRole.PACK_WRITER,
        system_prompt=_system_prompt(),
        user_prompt=render_pack_writer_inputs(inputs, PackPart.REST, core),
        output_schema=PackRestOutput,
        max_budget_usd=max_budget_usd,
    )


async def write_steerco_pack(
    llm: LLMPort,
    inputs: PackWriterInputs,
    *,
    core_only: bool = False,
    max_budget_usd: Decimal | None = None,
) -> PackDraft:
    """Draft the SteerCo Pack: the core first, then the rest unless skipped.

    Args:
        llm: The model port.
        inputs: What the pack is drafted from.
        core_only: Skip the rest call; its slides become placeholders.
        max_budget_usd: The spend cap left for the whole draft; each of the two calls gets
            exactly half of it, so together they never exceed it. None for no cap.

    Raises:
        LLMError: If the core call fails, or the rest call fails with anything but an
            ``LLMCallError`` (e.g. a configuration error or a replay miss); a rest call
            that fails with ``LLMCallError`` is logged and its slides become placeholders.
    """
    cap = None if max_budget_usd is None else max_budget_usd / CALLS
    core = await llm.call(build_pack_core_request(inputs, max_budget_usd=cap))
    rest: PackRestOutput | None = None
    if not core_only:
        try:
            rest = await llm.call(build_pack_rest_request(inputs, core, max_budget_usd=cap))
        except LLMCallError as error:
            logger.warning(
                "Pack writer rest call failed (%s); Budget, Actions and Appendix are placeholders",
                type(error).__name__,
                extra={"program_id": inputs.program_id, "error": type(error).__name__},
            )
    return assemble_pack_draft(
        core,
        rest,
        previous_actions=inputs.previous_actions,
        registry=inputs.registry,
        state=inputs.state,
    )


def previous_pack_actions(
    state: PackActionsStatePort, program_id: str, week: int
) -> tuple[PreviousAction, ...]:
    """Return the action list of the last final pack before ``week``; empty in week 1."""
    return state.last_final_pack_actions(program_id, week)
