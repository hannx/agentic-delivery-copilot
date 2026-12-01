"""The DM's request in an analyst's call: marked request and its prompt rule (FR-9).

The request is appended to the user prompt in the markers of
:mod:`delivery_copilot.domain.dm_request`; the rule explaining it, kept in
``prompts/dm_request.md`` and versioned like code, is appended to the system prompt. With no
request, the call is unchanged.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Final

from pydantic import BaseModel

from delivery_copilot.agents.untrusted_data import PROMPTS_DIR
from delivery_copilot.domain.dm_request import mark_dm_request
from delivery_copilot.ports.llm import LLMRequest

DM_REQUEST_RULE: Final = (PROMPTS_DIR / "dm_request.md").read_text(encoding="utf-8")
"""The rule appended to an analyst's system prompt when the run carries a request."""


def with_dm_request[T: BaseModel](request: LLMRequest[T], dm_request: str | None) -> LLMRequest[T]:
    """Return ``request`` with the DM's request and its rule; ``request`` itself for None."""
    if dm_request is None:
        return request
    return replace(
        request,
        system_prompt=f"{request.system_prompt.rstrip()}\n\n{DM_REQUEST_RULE}",
        user_prompt=f"{request.user_prompt.rstrip()}\n\n{mark_dm_request(dm_request)}",
    )
