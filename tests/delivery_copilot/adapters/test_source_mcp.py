"""The MCP source adapter loads a validated week; failures become data gaps (NFR-4, NFR-5)."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import anyio
import pytest
from mcp import Client, MCPError
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import REQUEST_TIMEOUT, CallToolResult

from delivery_contracts.source import (
    OPERATION_DATASETS,
    PROGRAMS_DATASET,
    WEEK_OPERATIONS,
    SourceOperation,
)
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.adapters.source_mcp import McpSource, ToolClient, _failure_reason
from delivery_copilot.domain.errors import SourceUnavailableError
from delivery_copilot.domain.runs import GapReason, SourceGap
from delivery_copilot.domain.untrusted_text import is_marked, unmark
from mcp_delivery_data.server import DEFAULT_DATA_ROOT, DEVELOPMENT_SEED, create_server

PROGRAM_ID = "PRG-ERP"
SEED_DIR = DEFAULT_DATA_ROOT / str(DEVELOPMENT_SEED)
SOURCE_SECRET_TEXT = "source-text-that-must-not-leak"  # noqa: S105  # marker text, not a password

# Any: replies hold parsed JSON.
Reply = dict[str, Any]
Tool = Callable[[str, int], Reply]


def _committed(week: int, name: str) -> Any:  # Any: parsed JSON of a data file
    return json.loads((SEED_DIR / f"week-{week:02d}" / f"{name}.json").read_text())


def _committed_tool(operation: SourceOperation) -> Tool:
    def tool(program_id: str, week: int) -> Reply:
        return {name: _committed(week, name) for name in OPERATION_DATASETS[operation]}

    return tool


def _server(overrides: dict[SourceOperation, Tool] | None = None) -> MCPServer:
    """A test source serving the committed seed, with some operations replaced."""
    server: MCPServer = MCPServer("test-source")
    tools = {op: _committed_tool(op) for op in WEEK_OPERATIONS} | (overrides or {})

    def list_programs() -> Reply:
        return {PROGRAMS_DATASET: [_committed(1, "program")]}

    server.add_tool(list_programs, name=SourceOperation.LIST_PROGRAMS.value)
    for operation, tool in tools.items():
        server.add_tool(_as_tool(tool), name=operation.value)
    return server


def _as_tool(tool: Tool) -> Tool:
    def wrapped(program_id: str, week: int) -> Reply:
        return tool(program_id, week)

    return wrapped


def _source(server: MCPServer, timeout_seconds: float = 30) -> McpSource:
    return McpSource(lambda: Client(server), timeout_seconds=timeout_seconds)


def test_lists_the_served_programs() -> None:
    programs = anyio.run(_source(create_server()).list_programs)
    assert [(program.program_id, program.weeks) for program in programs] == [(PROGRAM_ID, 10)]


def test_loads_every_dataset_of_a_committed_week_without_quarantine_or_gaps() -> None:
    snapshot = anyio.run(_source(create_server()).load_week, PROGRAM_ID, 3)
    expected = {name for names in OPERATION_DATASETS.values() for name in names}
    assert set(snapshot.datasets) == expected
    assert snapshot.program_id == PROGRAM_ID
    assert snapshot.week == 3
    assert snapshot.gaps == ()
    assert snapshot.quarantined_count == 0
    assert snapshot.datasets["program"].valid_count == 1
    assert snapshot.datasets["work_items"].valid_count > 0


def test_a_malformed_record_is_quarantined_and_counted() -> None:
    def work_items(program_id: str, week: int) -> Reply:
        items = _committed(week, "work_items")
        return {"work_items": [*items, {"work_item_id": "BAD-1"}]}

    snapshot = anyio.run(
        _source(_server({SourceOperation.GET_WORK_ITEMS: work_items})).load_week, PROGRAM_ID, 3
    )
    result = snapshot.datasets["work_items"]
    assert result.quarantined_count == 1
    assert result.valid_count == len(_committed(3, "work_items"))
    assert snapshot.gaps == ()


def test_an_error_reply_becomes_a_gap_without_source_text() -> None:
    def finance(program_id: str, week: int) -> Reply:
        raise ToolError(SOURCE_SECRET_TEXT)

    snapshot = anyio.run(
        _source(_server({SourceOperation.GET_FINANCE: finance})).load_week, PROGRAM_ID, 3
    )
    assert snapshot.gaps == (
        SourceGap(
            operation=SourceOperation.GET_FINANCE,
            datasets=OPERATION_DATASETS[SourceOperation.GET_FINANCE],
            reason=GapReason.ERROR_REPLY,
        ),
    )
    assert not set(OPERATION_DATASETS[SourceOperation.GET_FINANCE]) & set(snapshot.datasets)
    assert "work_items" in snapshot.datasets
    assert SOURCE_SECRET_TEXT not in repr(snapshot.gaps)


def test_a_missing_dataset_becomes_a_gap_for_that_dataset_only() -> None:
    def context(program_id: str, week: int) -> Reply:
        reply = _committed_tool(SourceOperation.GET_CONTEXT)(program_id, week)
        del reply["skus"]
        return reply

    snapshot = anyio.run(
        _source(_server({SourceOperation.GET_CONTEXT: context})).load_week, PROGRAM_ID, 3
    )
    assert snapshot.gaps == (
        SourceGap(
            operation=SourceOperation.GET_CONTEXT,
            datasets=("skus",),
            reason=GapReason.MISSING_DATASET,
        ),
    )
    assert "milestones" in snapshot.datasets
    assert "skus" not in snapshot.datasets


def test_a_list_dataset_that_is_not_a_list_becomes_a_gap() -> None:
    def staffing(program_id: str, week: int) -> Reply:
        return {"staffing": {"not": "a list"}}

    snapshot = anyio.run(
        _source(_server({SourceOperation.GET_STAFFING: staffing})).load_week, PROGRAM_ID, 3
    )
    assert snapshot.gaps == (
        SourceGap(
            operation=SourceOperation.GET_STAFFING,
            datasets=("staffing",),
            reason=GapReason.NOT_A_LIST,
        ),
    )


def test_a_slow_operation_becomes_a_timeout_gap() -> None:
    server = _server()

    async def transcripts(program_id: str, week: int) -> Reply:
        await anyio.sleep(5)
        return {"transcripts": []}

    server.remove_tool(SourceOperation.GET_TRANSCRIPTS.value)
    server.add_tool(transcripts, name=SourceOperation.GET_TRANSCRIPTS.value)
    snapshot = anyio.run(_source(server, timeout_seconds=0.2).load_week, PROGRAM_ID, 3)
    assert snapshot.gaps == (
        SourceGap(
            operation=SourceOperation.GET_TRANSCRIPTS,
            datasets=("transcripts",),
            reason=GapReason.TIMEOUT,
        ),
    )
    assert "work_items" in snapshot.datasets


@asynccontextmanager
async def _unreachable() -> AsyncIterator[ToolClient]:
    raise OSError(SOURCE_SECRET_TEXT)
    yield  # pragma: no cover  # makes this a generator


def _broken_source() -> McpSource:
    factory: Callable[[], AbstractAsyncContextManager[ToolClient]] = _unreachable
    return McpSource(factory, timeout_seconds=1)


def test_an_unreachable_source_makes_every_operation_a_gap() -> None:
    snapshot = anyio.run(_broken_source().load_week, PROGRAM_ID, 3)
    assert snapshot.datasets == {}
    assert snapshot.gaps == tuple(
        SourceGap(
            operation=operation,
            datasets=OPERATION_DATASETS[operation],
            reason=GapReason.CONNECTION,
        )
        for operation in WEEK_OPERATIONS
    )


def test_listing_programs_on_an_unreachable_source_is_unavailable() -> None:
    with pytest.raises(SourceUnavailableError, match="unavailable") as caught:
        anyio.run(_broken_source().list_programs)
    assert SOURCE_SECRET_TEXT not in str(caught.value)


def test_listing_programs_with_an_error_reply_is_unavailable() -> None:
    server = _server()

    def list_programs() -> Reply:
        raise ToolError(SOURCE_SECRET_TEXT)

    server.remove_tool(SourceOperation.LIST_PROGRAMS.value)
    server.add_tool(list_programs, name=SourceOperation.LIST_PROGRAMS.value)
    with pytest.raises(SourceUnavailableError) as caught:
        anyio.run(_source(server).list_programs)
    assert SOURCE_SECRET_TEXT not in str(caught.value)


def test_listing_programs_without_a_list_is_unavailable() -> None:
    server = _server()

    def list_programs() -> Reply:
        return {PROGRAMS_DATASET: "nope"}

    server.remove_tool(SourceOperation.LIST_PROGRAMS.value)
    server.add_tool(list_programs, name=SourceOperation.LIST_PROGRAMS.value)
    with pytest.raises(SourceUnavailableError):
        anyio.run(_source(server).list_programs)


def test_invalid_program_records_are_quarantined_not_listed() -> None:
    server = _server()

    def list_programs() -> Reply:
        return {PROGRAMS_DATASET: [_committed(1, "program"), {"program_id": "X"}]}

    server.remove_tool(SourceOperation.LIST_PROGRAMS.value)
    server.add_tool(list_programs, name=SourceOperation.LIST_PROGRAMS.value)
    programs = anyio.run(_source(server).list_programs)
    assert [program.program_id for program in programs] == [PROGRAM_ID]


def test_stdio_source_runs_the_module_with_this_interpreter() -> None:
    source = McpSource.stdio("mcp_delivery_data.server", ("--seed", "42"), timeout_seconds=60)

    async def load() -> tuple[int, int]:
        programs = await source.list_programs()
        snapshot = await source.load_week(PROGRAM_ID, 3)
        return programs[0].weeks, len(snapshot.gaps)

    assert anyio.run(load) == (10, 0)


class _ScriptedClient:
    """Answers the first ``ok_calls`` calls from the committed seed, then does ``then``."""

    def __init__(self, ok_calls: int, then: Callable[[], Any]) -> None:
        self.ok_calls = ok_calls
        self.then = then
        self.calls = 0

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any] | None = None,
        read_timeout_seconds: float | None = None,
    ) -> CallToolResult:
        self.calls += 1
        if self.calls > self.ok_calls:
            await self.then()
        assert arguments is not None
        reply = _committed_tool(SourceOperation(name))(PROGRAM_ID, arguments["week"])
        return CallToolResult(content=[], structured_content=reply, is_error=False)


def _scripted_source(client: _ScriptedClient, timeout_seconds: float = 1) -> McpSource:
    @asynccontextmanager
    async def connect() -> AsyncIterator[ToolClient]:
        yield client

    return McpSource(connect, timeout_seconds=timeout_seconds)


def test_a_session_failing_partway_keeps_loaded_datasets_and_gaps_the_rest() -> None:
    async def closed() -> None:
        raise anyio.ClosedResourceError

    snapshot = anyio.run(_scripted_source(_ScriptedClient(2, closed)).load_week, PROGRAM_ID, 3)
    done = WEEK_OPERATIONS[:2]
    loaded = {name for operation in done for name in OPERATION_DATASETS[operation]}
    assert set(snapshot.datasets) == loaded
    assert snapshot.gaps == tuple(
        SourceGap(
            operation=operation,
            datasets=OPERATION_DATASETS[operation],
            reason=GapReason.CONNECTION,
        )
        for operation in WEEK_OPERATIONS[2:]
    )


def test_running_out_of_session_budget_gaps_pending_operations_as_timeouts() -> None:
    async def hang() -> None:
        await anyio.sleep(10)

    source = _scripted_source(_ScriptedClient(1, hang), timeout_seconds=0.05)
    snapshot = anyio.run(source.load_week, PROGRAM_ID, 3)
    assert set(snapshot.datasets) == set(OPERATION_DATASETS[WEEK_OPERATIONS[0]])
    assert snapshot.gaps == tuple(
        SourceGap(
            operation=operation,
            datasets=OPERATION_DATASETS[operation],
            reason=GapReason.TIMEOUT,
        )
        for operation in WEEK_OPERATIONS[1:]
    )


def test_a_programming_error_propagates_instead_of_becoming_a_gap() -> None:
    async def bug() -> None:
        raise KeyError("bug")

    with pytest.raises(KeyError):
        anyio.run(_scripted_source(_ScriptedClient(1, bug)).load_week, PROGRAM_ID, 3)


def test_a_group_of_timeouts_is_a_timeout() -> None:
    group = ExceptionGroup(
        "all timed out", [TimeoutError(), MCPError(code=REQUEST_TIMEOUT, message="slow")]
    )
    assert _failure_reason(group) == GapReason.TIMEOUT


def test_a_mixed_group_is_a_connection_failure() -> None:
    group = ExceptionGroup("mixed", [TimeoutError(), OSError()])
    assert _failure_reason(group) == GapReason.CONNECTION


def test_disabled_operations_are_not_called_and_become_gaps_in_interface_order() -> None:
    called: list[str] = []

    def spy(operation: SourceOperation) -> Tool:
        def tool(program_id: str, week: int) -> Reply:
            called.append(operation.value)
            return _committed_tool(operation)(program_id, week)

        return tool

    server = _server({operation: spy(operation) for operation in WEEK_OPERATIONS})
    source = McpSource(
        lambda: Client(server),
        timeout_seconds=30,
        disabled_operations=(SourceOperation.GET_TRANSCRIPTS, SourceOperation.GET_FINANCE),
    )
    snapshot = anyio.run(source.load_week, PROGRAM_ID, 3)
    assert called == ["get_program", "get_work_items", "get_staffing", "get_context"]
    assert snapshot.gaps == tuple(
        SourceGap(
            operation=operation, datasets=OPERATION_DATASETS[operation], reason=GapReason.DISABLED
        )
        for operation in (SourceOperation.GET_FINANCE, SourceOperation.GET_TRANSCRIPTS)
    )
    assert "transcripts" not in snapshot.datasets
    assert "work_items" in snapshot.datasets


def test_an_unreachable_source_still_reports_disabled_operations_as_disabled() -> None:
    factory: Callable[[], AbstractAsyncContextManager[ToolClient]] = _unreachable
    source = McpSource(
        factory, timeout_seconds=1, disabled_operations=(SourceOperation.GET_TRANSCRIPTS,)
    )
    snapshot = anyio.run(source.load_week, PROGRAM_ID, 3)
    reasons = {gap.operation: gap.reason for gap in snapshot.gaps}
    assert reasons[SourceOperation.GET_TRANSCRIPTS] is GapReason.DISABLED
    assert reasons[SourceOperation.GET_FINANCE] is GapReason.CONNECTION
    assert [gap.operation for gap in snapshot.gaps] == list(WEEK_OPERATIONS)


def test_stdio_source_keeps_its_disabled_operations() -> None:
    source = McpSource.stdio(
        "mcp_delivery_data.server",
        timeout_seconds=60,
        disabled_operations=(SourceOperation.GET_TRANSCRIPTS,),
    )
    assert source.disabled_operations == frozenset({SourceOperation.GET_TRANSCRIPTS})


@pytest.mark.parametrize("week", [1, 4, 8])
def test_every_free_text_field_of_transcripts_and_work_items_is_marked(week: int) -> None:
    snapshot = anyio.run(_source(create_server()).load_week, PROGRAM_ID, week)
    transcripts = [t for t in snapshot.datasets["transcripts"].valid if isinstance(t, Transcript)]
    utterances = [u for t in transcripts for u in t.utterances]
    assert utterances
    assert all(is_marked(u.text) for u in utterances)
    assert not any(is_marked(u.utterance_id) or is_marked(u.speaker_id) for u in utterances)
    items = [i for i in snapshot.datasets["work_items"].valid if isinstance(i, WorkItem)]
    assert items
    for item in items:
        assert is_marked(item.title)
        assert item.description is None or is_marked(item.description)
        assert all(is_marked(criterion) for criterion in item.acceptance_criteria)
        assert not is_marked(item.work_item_id)
    raw = {item["work_item_id"]: item for item in _committed(week, "work_items")}
    assert {i.work_item_id: unmark(i.title) for i in items} == {
        key: value["title"] for key, value in raw.items()
    }
