"""The Follow-up query tools: deterministic queries an agent may call, never compute itself (G-8).

Each tool calls the :class:`QuerySession` bound to the current run with
:func:`bind_query_session`, which registers every number of the result as a fact and returns
it as JSON. The tools are static ``SdkMcpTool``s (the product toolbox is a fixed list), so the
per-run session lives in a ``ContextVar``: the SDK runs in-process tool handlers in tasks
started inside the call, which inherit the context. Every data problem (no bound session,
invalid arguments, a :class:`QueryError`) comes back as an error result with a fixed reason; a
``FactRegistryError`` is a programming error and propagates.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Final

from claude_agent_sdk import SdkMcpTool, tool
from pydantic import BaseModel, ConfigDict, ValidationError

from delivery_contracts.base import SourceId
from delivery_copilot.domain.queries import QueryError
from delivery_copilot.domain.query_session import QuerySession

logger = logging.getLogger(__name__)

NO_SESSION: Final = "no Weekly Run is open for questions"
"""The reason a query tool gives when no session is bound."""

_SESSION: ContextVar[QuerySession | None] = ContextVar("query_session", default=None)


@contextmanager
def bind_query_session(session: QuerySession) -> Iterator[None]:
    """Make ``session`` the one the query tools use until the block ends."""
    token = _SESSION.set(session)
    try:
        yield
    finally:
        _SESSION.reset(token)


class _NoArgs(BaseModel):
    """The ranking tool takes no arguments."""

    model_config = ConfigDict(extra="forbid")


class _HoursArgs(BaseModel):
    """Arguments of the hours tool."""

    model_config = ConfigDict(extra="forbid", strict=True)

    workstream_id: SourceId


class _DependencyArgs(BaseModel):
    """Arguments of the Dependency tool."""

    model_config = ConfigDict(extra="forbid", strict=True)

    dependency_id: SourceId | None = None


# Any: SDK tool handlers take and return untyped JSON-like dicts.
def _error(reason: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": reason}], "is_error": True}


def _answer[A: BaseModel](
    name: str,
    model: type[A],
    args: Any,  # Any: the model's arguments, untyped JSON
    run: Callable[[QuerySession, A], BaseModel],
) -> dict[str, Any]:
    session = _SESSION.get()
    if session is None:
        return _error(NO_SESSION)
    try:
        parsed = model.model_validate(args)
    except ValidationError as error:
        fields = sorted(
            {".".join(str(part) for part in e["loc"]) or "arguments" for e in error.errors()}
        )
        return _error(f"invalid arguments: {', '.join(fields)}")
    try:
        result = run(session, parsed)
    except QueryError as error:
        logger.info("Query tool %s gave no answer: %s", name, error, extra={"tool": name})
        return _error(str(error))
    return {"content": [{"type": "text", "text": result.model_dump_json()}]}


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema.setdefault("required", [])
    return schema


RANK_SKUS: Final = "rank_skus_by_blocked_uat_scenarios"
HOURS: Final = "hours_by_work_item"
DEPENDENCY: Final = "work_items_blocked_by_dependency"


@tool(
    RANK_SKUS,
    "Rank SKUs by the blocked UAT scenarios they are the primary blocker of, with the running "
    "percentage of blocked scenarios covered and the Pareto set: the fewest top SKUs that "
    "cover at least 80%. Every number is a fact ID with its value text.",
    _schema(_NoArgs),
)
async def rank_skus_tool(args: Any) -> dict[str, Any]:  # Any: untyped JSON
    """Answer the SKU ranking for the bound week."""
    return _answer(
        RANK_SKUS, _NoArgs, args, lambda session, _: session.rank_skus_by_blocked_uat_scenarios()
    )


@tool(
    HOURS,
    "Hours logged up to the week on each Work Item of one Workstream, most first, with each "
    "Estimate and the Workstream total. Every number is a fact ID with its value text.",
    _schema(_HoursArgs),
)
async def hours_tool(args: Any) -> dict[str, Any]:  # Any: untyped JSON
    """Answer hours by Work Item for one Workstream of the bound week."""
    return _answer(
        HOURS, _HoursArgs, args, lambda session, a: session.hours_by_work_item(a.workstream_id)
    )


@tool(
    DEPENDENCY,
    "Work Items linked to a Dependency (listed by it or listing it), each with its latest status "
    "and critical-path flag, and the Dependency's status; without a Dependency ID, every Blocked "
    "Dependency. Counts are fact IDs with their value text.",
    _schema(_DependencyArgs),
)
async def dependency_tool(args: Any) -> dict[str, Any]:  # Any: untyped JSON
    """Answer the Work Items linked to a Dependency in the bound week."""
    return _answer(
        DEPENDENCY,
        _DependencyArgs,
        args,
        lambda session, a: session.work_items_blocked_by_dependency(a.dependency_id),
    )


# Any: SDK tools take untyped JSON-like arguments.
QUERY_TOOLS: Final[tuple[SdkMcpTool[Any], ...]] = (rank_skus_tool, hours_tool, dependency_tool)
"""The Follow-up query tools, in the product toolbox."""
