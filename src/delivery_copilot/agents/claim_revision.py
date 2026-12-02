"""The revision request of the verification gate (Story 3.9, AD-7, FR-46).

A revision call is the analyst's own request, rebuilt as for its first call (with the DM's
request), plus the rule ``prompts/claim_revision.md`` at the end of the system prompt and the
marked block of failing Claims (:func:`mark_claim_revision`) at the end of the task text. It
asks for a :class:`ClaimRevisionOutput`, in the analyst's own role, with the same subagents
(the Follow-up orchestrator revises with its readers, Story 6.2).
"""

from __future__ import annotations

from collections.abc import Iterable
from decimal import Decimal
from typing import Any, Final

from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_copilot.agents.prompts import load_prompt
from delivery_copilot.domain.claim_revision import FailingClaim, mark_claim_revision
from delivery_copilot.ports.llm import LLMRequest

CLAIM_REVISION_PROMPT: Final = "claim_revision"
CLAIM_REVISION_RULE: Final = load_prompt(CLAIM_REVISION_PROMPT)
"""The rule appended to the analyst's system prompt in a revision call."""


def build_claim_revision_request(
    request: LLMRequest[Any],
    failing: Iterable[FailingClaim],
    *,
    attempt: int,
    max_budget_usd: Decimal | None,
) -> LLMRequest[ClaimRevisionOutput]:
    """Return the revision call of the analyst whose own request is ``request``.

    Args:
        request: The analyst's request, rebuilt with the DM's request.
        failing: The Claims sent back and the checks each failed.
        attempt: The attempt the revision makes (2 for the first revision).
        max_budget_usd: The call's share of what is left of the run's spend cap.
    """
    block = mark_claim_revision(failing, attempt=attempt)
    return LLMRequest(
        role=request.role,
        system_prompt=f"{request.system_prompt.rstrip()}\n\n{CLAIM_REVISION_RULE}",
        user_prompt=f"{request.user_prompt.rstrip()}\n\n{block}",
        output_schema=ClaimRevisionOutput,
        max_budget_usd=max_budget_usd,
        subagents=request.subagents,
    )
