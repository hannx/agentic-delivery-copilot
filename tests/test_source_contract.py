"""Source contract: what every Program source must do, whatever its implementation.

Each entry of :data:`SOURCES` opens a session on one source. Every contract check runs against
every registered source, so adding a source (Jira, GitHub, ...) is one registry entry. The
checks know only the operations and datasets of :mod:`delivery_contracts.source`.
"""

from __future__ import annotations

import sys
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any, Protocol

import anyio
import pytest
from mcp import Client, StdioServerParameters

from delivery_contracts.boundary import validate_records
from delivery_contracts.program import Program
from delivery_contracts.source import (
    DATASET_MODELS,
    OBJECT_DATASETS,
    OPERATION_DATASETS,
    PLAN_DATASETS,
    PROGRAMS_DATASET,
    WEEK_OPERATIONS,
    SourceOperation,
)
from mcp_delivery_data.server import create_server

TIMEOUT_SECONDS = 60
"""Longest one source may take for the whole contract, so a hung source fails, not hangs."""

# Any: replies hold parsed JSON.
Reply = dict[str, Any]


class SourceCallError(Exception):
    """The source refused a call."""


class SourceSession(Protocol):
    """An open connection to a source, seen through the source interface only."""

    async def operations(self) -> list[str]:
        """Return the names of the operations the source offers."""
        ...

    async def call(self, operation: str, arguments: dict[str, object]) -> Reply:
        """Call one operation and return its reply.

        Raises:
            SourceCallError: If the source refuses the call; the message is the source's.
        """
        ...


SourceFactory = Callable[[], AbstractAsyncContextManager[SourceSession]]


class McpSession:
    """A source session over an MCP client."""

    def __init__(self, client: Client) -> None:
        """Wrap a connected client."""
        self.client = client

    async def operations(self) -> list[str]:
        """Return the tool names."""
        return [tool.name for tool in (await self.client.list_tools()).tools]

    async def call(self, operation: str, arguments: dict[str, object]) -> Reply:
        """Call the tool and return its structured reply."""
        result = await self.client.call_tool(operation, arguments)
        if result.is_error:
            raise SourceCallError(" ".join(getattr(block, "text", "") for block in result.content))
        reply = result.structured_content
        assert isinstance(reply, dict)
        return reply


@asynccontextmanager
async def _mcp_in_process() -> AsyncIterator[SourceSession]:
    async with Client(create_server()) as client:
        yield McpSession(client)


@asynccontextmanager
async def _mcp_stdio() -> AsyncIterator[SourceSession]:
    command = StdioServerParameters(command=sys.executable, args=["-m", "mcp_delivery_data.server"])
    async with Client(command) as client:
        yield McpSession(client)


SOURCES: dict[str, SourceFactory] = {
    "mcp-in-process": _mcp_in_process,
    "mcp-stdio": _mcp_stdio,
}
"""Every source the contract is checked against."""


async def _programs(session: SourceSession) -> list[Program]:
    reply = await session.call(SourceOperation.LIST_PROGRAMS, {})
    assert list(reply) == [PROGRAMS_DATASET]
    programs = [Program.model_validate(raw) for raw in reply[PROGRAMS_DATASET]]
    assert programs
    return programs


async def offers_exactly_the_read_operations(session: SourceSession) -> None:
    assert sorted(await session.operations()) == sorted(SourceOperation)


async def lists_valid_programs(session: SourceSession) -> None:
    programs = await _programs(session)
    assert len({program.program_id for program in programs}) == len(programs)


def _weeks_in(value: object) -> list[int]:
    """Return every ``week`` value found anywhere in parsed JSON."""
    if isinstance(value, dict):
        own = [value["week"]] if "week" in value else []
        return own + [week for item in value.values() for week in _weeks_in(item)]
    if isinstance(value, list):
        return [week for item in value for week in _weeks_in(item)]
    return []


async def serves_every_week_as_valid_known_records(session: SourceSession) -> None:
    for program in await _programs(session):
        for week in range(1, program.weeks + 1):
            for operation in WEEK_OPERATIONS:
                arguments: dict[str, object] = {"program_id": program.program_id, "week": week}
                reply = await session.call(operation, arguments)
                assert set(reply) == set(OPERATION_DATASETS[operation])
                for name, records in reply.items():
                    batch = [records] if name in OBJECT_DATASETS else records
                    result = validate_records(DATASET_MODELS[name], batch, source=name)
                    assert result.quarantined_count == 0, (name, week)
                    if name not in PLAN_DATASETS:
                        assert all(seen <= week for seen in _weeks_in(records)), (name, week)


async def refuses_weeks_outside_the_program(session: SourceSession) -> None:
    for program in await _programs(session):
        for week in (0, -1, program.weeks + 1):
            for operation in WEEK_OPERATIONS:
                arguments: dict[str, object] = {"program_id": program.program_id, "week": week}
                with pytest.raises(SourceCallError):
                    await session.call(operation, arguments)


async def refuses_an_unknown_program(session: SourceSession) -> None:
    for operation in WEEK_OPERATIONS:
        with pytest.raises(SourceCallError):
            await session.call(operation, {"program_id": "PRG-UNKNOWN", "week": 1})


async def refuses_path_shaped_program_ids(session: SourceSession) -> None:
    for operation in WEEK_OPERATIONS:
        for program_id in ("../evals", "../../evals/answer_keys", "/etc/passwd", "."):
            with pytest.raises(SourceCallError):
                await session.call(operation, {"program_id": program_id, "week": 1})


CONTRACT: list[Callable[[SourceSession], Awaitable[None]]] = [
    offers_exactly_the_read_operations,
    lists_valid_programs,
    serves_every_week_as_valid_known_records,
    refuses_weeks_outside_the_program,
    refuses_an_unknown_program,
    refuses_path_shaped_program_ids,
]


@pytest.mark.parametrize("source", list(SOURCES))
def test_source_meets_the_contract(source: str) -> None:
    async def run() -> None:
        with anyio.fail_after(TIMEOUT_SECONDS):
            async with SOURCES[source]() as session:
                for check in CONTRACT:
                    await check(session)

    anyio.run(run)
