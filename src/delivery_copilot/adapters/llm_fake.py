"""FakeLLM: canned structured outputs per role, so agents are tested without a model."""

from __future__ import annotations

from collections import deque
from collections.abc import Mapping, Sequence
from typing import Any

from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.ports.llm import LLMError, LLMRequest


class FakeLLMError(LLMError):
    """The fake has no fitting canned output for a request."""


class FakeLLM:
    """Returns canned outputs in order for each role and records every request."""

    def __init__(self, canned: Mapping[AgentRole, Sequence[BaseModel]]) -> None:
        """Keep a queue of outputs per role."""
        self._canned = {role: deque(outputs) for role, outputs in canned.items()}
        self.requests: list[LLMRequest[Any]] = []

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Return the role's next canned output.

        Raises:
            FakeLLMError: The role has no output left, or the next one is not an
                instance of the request's schema.
        """
        self.requests.append(request)
        role = request.role.value
        queue = self._canned.get(request.role)
        if not queue:
            raise FakeLLMError(f"no canned output left for role {role}")
        output = queue.popleft()
        if not isinstance(output, request.output_schema):
            raise FakeLLMError(
                f"canned output for role {role} is {type(output).__name__},"
                f" not {request.output_schema.__name__}"
            )
        return output
