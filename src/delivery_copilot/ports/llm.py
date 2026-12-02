"""LLMPort: the only path to a model (AD-9, AD-15).

A request names the agent role, the prompts and the Pydantic model the answer must
validate against; every implementation returns an instance of that model.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Final, Protocol

from pydantic import BaseModel

from delivery_contracts.model_roles import NAME_PATTERN, AgentRole

_SUBAGENT_NAME: Final = re.compile(NAME_PATTERN)


@dataclass(frozen=True)
class Subagent:
    """An SDK subagent a call may start with the ``Agent`` tool (Story 6.2).

    Its model, effort, tools and turn limit come from the role's config under the same name;
    the request carries what the model reads: when to use it and its prompt.

    Attributes:
        name: The subagent's name; the role's config must define it.
        description: When the orchestrator should start it.
        prompt: Its system prompt.
    """

    name: str
    description: str
    prompt: str

    def __post_init__(self) -> None:
        """Reject a name that is not plain and a blank description or prompt."""
        if not _SUBAGENT_NAME.fullmatch(self.name):
            raise ValueError(f"subagent name {self.name!r} is not a plain lowercase name")
        if not self.description.strip() or not self.prompt.strip():
            raise ValueError(f"subagent {self.name} needs a description and a prompt")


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
        subagents: SDK subagents the call may start (Story 6.2); none for an analyst.
    """

    role: AgentRole
    system_prompt: str
    user_prompt: str
    output_schema: type[T]
    max_budget_usd: Decimal | None = None
    subagents: tuple[Subagent, ...] = ()

    def __post_init__(self) -> None:
        """Reject blank prompts and two subagents of one name."""
        if not self.system_prompt.strip():
            raise ValueError(f"system_prompt must not be blank (role {self.role.value})")
        if not self.user_prompt.strip():
            raise ValueError(f"user_prompt must not be blank (role {self.role.value})")
        names = [subagent.name for subagent in self.subagents]
        repeated = sorted({name for name in names if names.count(name) > 1})
        if repeated:
            raise ValueError(f"two subagents are named {', '.join(repeated)}")

    def input_key(self) -> str:
        """Return the SHA-256 hex digest identifying this call's input for replay.

        The digest covers role, both prompts and the output schema's title and JSON
        schema, serialised as canonical JSON (sorted keys), so dict order never matters. The
        subagents are covered only when there are some, so the keys of calls recorded before
        subagents existed stay valid.
        """
        schema = self.output_schema.model_json_schema()
        content: dict[str, object] = {
            "role": self.role.value,
            "system_prompt": self.system_prompt,
            "user_prompt": self.user_prompt,
            "schema_title": schema.get("title", self.output_schema.__name__),
            "schema": schema,
        }
        if self.subagents:
            content["subagents"] = [
                {"name": s.name, "description": s.description, "prompt": s.prompt}
                for s in self.subagents
            ]
        canonical = json.dumps(
            content,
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
