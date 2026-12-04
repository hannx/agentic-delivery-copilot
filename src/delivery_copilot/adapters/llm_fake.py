"""FakeLLM: canned structured outputs per role, so agents are tested without a model.

A canned item may also be an exception, raised in its turn (e.g. a budget stop). A role may
have a function instead of a list: it answers each of the role's calls from the request. With a
tracer, each call records an ``agent_call`` event with the given usage and cost, so spend
caps and Run Report cost lines can be tested with no model.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Mapping, Sequence
from decimal import Decimal
from typing import Any

from pydantic import BaseModel

from delivery_contracts.model_roles import AgentRole
from delivery_copilot.domain.tracing import TraceEvent, TraceKind, Usage
from delivery_copilot.ports.llm import LLMError, LLMRequest
from delivery_copilot.ports.trace import TracePort

# Any: a request asks for its own output schema.
Responder = Callable[[LLMRequest[Any]], BaseModel]
"""Answers each call of a role from its request."""
Canned = Mapping[AgentRole, Sequence[BaseModel | BaseException] | Responder]


class FakeLLMError(LLMError):
    """The fake has no fitting canned output for a request."""


class FakeLLM:
    """Returns canned outputs in order for each role and records every request."""

    def __init__(
        self,
        canned: Canned,
        tracer: TracePort | None = None,
        usage: Usage | None = None,
        cost_usd: Decimal | None = None,
    ) -> None:
        """Keep a queue of outputs (or exceptions to raise) per role.

        Args:
            canned: What each role's calls return or raise, in order, or a function doing it.
            tracer: Where each call is traced as an ``agent_call``; None traces nothing.
            usage: Token counts each traced call reports.
            cost_usd: Cost each traced call reports; None reports no cost.
        """
        self._canned: dict[AgentRole, deque[BaseModel | BaseException]] = {}
        self._responders: dict[AgentRole, Responder] = {}
        for role, outputs in canned.items():
            if isinstance(outputs, Sequence):
                self._canned[role] = deque(outputs)
            else:
                self._responders[role] = outputs
        self.tracer = tracer
        self._usage = usage
        self._cost = cost_usd
        self.requests: list[LLMRequest[Any]] = []

    async def call[T: BaseModel](self, request: LLMRequest[T]) -> T:
        """Return the role's next canned output, or raise its next canned exception.

        Raises:
            FakeLLMError: The role has no output left, or the next one is not an
                instance of the request's schema.
        """
        self.requests.append(request)
        role = request.role.value
        output = self._next(request)
        if isinstance(output, BaseException):
            self._trace(request, None, type(output).__name__)
            raise output
        if not isinstance(output, request.output_schema):
            raise FakeLLMError(
                f"canned output for role {role} is {type(output).__name__},"
                f" not {request.output_schema.__name__}"
            )
        self._trace(request, output, None)
        return output

    def _next(self, request: LLMRequest[Any]) -> BaseModel | BaseException:
        responder = self._responders.get(request.role)
        if responder is not None:
            return responder(request)
        queue = self._canned.get(request.role)
        if not queue:
            raise FakeLLMError(f"no canned output left for role {request.role.value}")
        return queue.popleft()

    def _trace(self, request: LLMRequest[Any], output: BaseModel | None, error: str | None) -> None:
        if self.tracer is None:
            return
        self.tracer.record(
            TraceEvent(
                kind=TraceKind.AGENT_CALL,
                name=request.role.value,
                role=request.role.value,
                output=None if output is None else output.model_dump(mode="json"),
                usage=self._usage,
                cost_usd=self._cost,
                budget_usd=request.max_budget_usd,
                is_error=error is not None,
                error=error,
            )
        )
