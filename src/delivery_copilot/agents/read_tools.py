"""The Follow-up read tools: the week's utterances and Work Items for the reader subagents.

``find_utterances`` (the Transcript reader's tool) and ``find_work_items`` (the Work Item
reader's tool) call the :class:`WeekReader` bound with :func:`bind_week_reader` for the
Follow-up's call, like the query tools call their bound session (Story 6.1). They return
capped, marked source text with how many records matched and were left out; they register
no fact. Every data problem (no bound week, invalid arguments, a :class:`QueryError`) comes
back as an error result with a fixed reason that never echoes an argument value.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any, Final

from claude_agent_sdk import SdkMcpTool, tool
from pydantic import BaseModel, ConfigDict, ValidationError

from delivery_contracts.base import SourceId, Text
from delivery_contracts.work_items import WorkItemStatus
from delivery_copilot.agents.query_tools import NO_SESSION
from delivery_copilot.domain.queries import QueryError
from delivery_copilot.domain.week_reads import WeekReader

logger = logging.getLogger(__name__)

_READER: ContextVar[WeekReader | None] = ContextVar("week_reader", default=None)


@contextmanager
def bind_week_reader(reader: WeekReader) -> Iterator[None]:
    """Make ``reader`` the one the read tools use until the block ends."""
    token = _READER.set(reader)
    try:
        yield
    finally:
        _READER.reset(token)


class _UtteranceArgs(BaseModel):
    """Arguments of ``find_utterances``."""

    model_config = ConfigDict(extra="forbid", strict=True)

    contains: Text | None = None
    speaker_id: SourceId | None = None


class _WorkItemArgs(BaseModel):
    """Arguments of ``find_work_items``."""

    model_config = ConfigDict(extra="forbid")

    contains: Text | None = None
    workstream_id: SourceId | None = None
    status: WorkItemStatus | None = None


# Any: SDK tool handlers take and return untyped JSON-like dicts.
def _error(reason: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": reason}], "is_error": True}


def _answer[A: BaseModel](
    name: str,
    model: type[A],
    args: Any,  # Any: the tool's arguments, untyped JSON
    run: Callable[[WeekReader, A], BaseModel],
) -> dict[str, Any]:
    reader = _READER.get()
    if reader is None:
        return _error(NO_SESSION)
    try:
        parsed = model.model_validate(args)
    except ValidationError as error:
        fields = sorted(
            {".".join(str(part) for part in e["loc"]) or "arguments" for e in error.errors()}
        )
        return _error(f"invalid arguments: {', '.join(fields)}")
    try:
        result = run(reader, parsed)
    except QueryError as error:
        logger.info("Read tool %s gave no answer: %s", name, error, extra={"tool": name})
        return _error(str(error))
    return {"content": [{"type": "text", "text": result.model_dump_json()}]}


def _schema(model: type[BaseModel]) -> dict[str, Any]:
    schema = model.model_json_schema()
    schema.setdefault("required", [])
    return schema


FIND_UTTERANCES: Final = "find_utterances"
FIND_WORK_ITEMS: Final = "find_work_items"


@tool(
    FIND_UTTERANCES,
    "Find what was said in the week's meetings: utterances holding some words (any case) "
    "and/or said by one Speaker ID, in meeting order, each with its Transcript, Speaker ID, "
    "speaker role and text marked as untrusted data. At most the configured number come back; "
    "the result says how many matched and how many were left out.",
    _schema(_UtteranceArgs),
)
async def find_utterances_tool(args: Any) -> dict[str, Any]:  # Any: untyped JSON
    """Find utterances of the bound week."""
    return _answer(
        FIND_UTTERANCES,
        _UtteranceArgs,
        args,
        lambda reader, a: reader.find_utterances(contains=a.contains, speaker_id=a.speaker_id),
    )


@tool(
    FIND_WORK_ITEMS,
    "Find the week's Work Items by words in their title or description (any case), by "
    "Workstream and/or by latest status, ordered by Work Item ID, each with its status, owner "
    "role, critical-path flag, due dates, Dependencies and text marked as untrusted data. At "
    "most the configured number come back; the result says how many matched and were left out.",
    _schema(_WorkItemArgs),
)
async def find_work_items_tool(args: Any) -> dict[str, Any]:  # Any: untyped JSON
    """Find Work Items of the bound week."""
    return _answer(
        FIND_WORK_ITEMS,
        _WorkItemArgs,
        args,
        lambda reader, a: reader.find_work_items(
            contains=a.contains, workstream_id=a.workstream_id, status=a.status
        ),
    )


# Any: SDK tools take untyped JSON-like arguments.
READ_TOOLS: Final[tuple[SdkMcpTool[Any], ...]] = (find_utterances_tool, find_work_items_tool)
"""The Follow-up read tools, in the product toolbox."""
