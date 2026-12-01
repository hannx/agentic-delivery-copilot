"""LLMPort: the only path to a model (AD-9, AD-15).

A request names the agent role, the prompts and the Pydantic model the answer must
validate against; every implementation returns an instance of that model.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole


@dataclass(frozen=True)
class LLMRequest[T: BaseModel]:
    """One structured model call.

    Attributes:
        role: The agent role making the call; selects model, effort, tools and Skills.
        system_prompt: The explicit system prompt; must not be blank.
        user_prompt: The task text for this call.
        output_schema: The Pydantic model the answer is validated against.
        max_budget_usd: What is left of the run's spend cap for this call; None for no
            cap. It does not change what the call asks, so it is not in the replay key.
    """

    role: AgentRole
    system_prompt: str
    user_prompt: str
    output_schema: type[T]
    max_budget_usd: Decimal | None = None

    def __post_init__(self) -> None:
        """Reject blank prompts, so no call runs on a default or empty prompt."""
        if not self.system_prompt.strip():
            raise ValueError(f"system_prompt must not be blank (role {self.role.value})")
        if not self.user_prompt.strip():
            raise ValueError(f"user_prompt must not be blank (role {self.role.value})")

    def input_key(self) -> str:
        """Return the SHA-256 hex digest identifying this call's input for replay.

        The digest covers role, both prompts and the output schema's title and JSON
        schema, serialised as canonical JSON (sorted keys), so dict order never matters.
        """
        schema = self.output_schema.model_json_schema()
        canonical = json.dumps(
            {
                "role": self.role.value,
                "system_prompt": self.system_prompt,
                "user_prompt": self.user_prompt,
                "schema_title": schema.get("title", self.output_schema.__name__),
                "schema": schema,
            },
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
        )
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class LLMPort(Protocol):
    """Calls a model for one role and returns a validated structured answer."""

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Run ``request`` and return its validated output."""
        ...


class LLMError(Exception):
    """Base class for every LLMPort failure.

    ``detail`` says why the call failed in the model runtime's own words (subtype, error
    text, exit code), already redacted and cut by the adapter; None when it gave no reason.
    """

    def __init__(self, message: str = "", *, detail: str | None = None) -> None:
        """Keep the message and the redacted reason, if any."""
        super().__init__(message)
        self.detail = detail


class LLMCallError(LLMError):
    """A model call failed or returned output that does not fit the schema."""


class LLMBudgetExceededError(LLMCallError):
    """The call stopped because it reached its spend cap (SDK ``error_max_budget_usd``)."""


class LLMTurnLimitError(LLMCallError):
    """The call stopped because it reached its turn limit (SDK ``error_max_turns``)."""


class LLMTimeoutError(LLMCallError):
    """The call did not finish within its timeout and was stopped."""


class LLMConfigError(LLMError):
    """An LLM adapter was configured inconsistently, e.g. a role names a missing tool."""


class ReplayMissError(LLMError):
    """A replayed run asked for a call that was never recorded."""

    def __init__(self, role: AgentRole, key: str) -> None:
        """Name the role and input key that had no recording."""
        super().__init__(f"no recorded call for role {role.value}, key {key}")
        self.role = role
        self.key = key
