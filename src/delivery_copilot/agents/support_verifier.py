"""The Citation support verifier's request: Claims with the text they cite (FR-39, FR-46).

The Claims were written by a model and the cited text comes from the Program's sources, so
both are marked as untrusted data, one block each, under an ID written by code.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Final

from delivery_contracts.model_roles import AgentRole
from delivery_contracts.support_verifier import SupportVerdicts
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.agents.untrusted_data import with_untrusted_data_rule
from delivery_copilot.domain.claim_support import SupportPair
from delivery_copilot.domain.untrusted_text import mark_untrusted
from delivery_copilot.ports.llm import LLMRequest

SUPPORT_PROMPT: Final = with_untrusted_data_rule(load_prompt("support_verifier"))


def _block(claim_id: str, pair: SupportPair) -> str:
    return (
        f"Claim {claim_id}:\n{mark_untrusted(pair.text)}\n"
        f"Cited text of {claim_id}:\n{mark_untrusted(pair.evidence)}"
    )


def build_support_request(
    pairs: Mapping[str, SupportPair], *, max_budget_usd: Decimal | None
) -> LLMRequest[SupportVerdicts]:
    """Return the call that judges ``pairs``, given by Claim ID."""
    return LLMRequest(
        role=AgentRole.SUPPORT_VERIFIER,
        system_prompt=SUPPORT_PROMPT,
        user_prompt="\n\n".join(_block(claim_id, pair) for claim_id, pair in pairs.items()),
        output_schema=SupportVerdicts,
        max_budget_usd=max_budget_usd,
    )
