"""Read-only MCP server: tools, fidelity to the generator, errors and data-root guards."""

from __future__ import annotations

import hashlib
import random
import shutil
import sys
from collections.abc import Callable, Sequence
from datetime import UTC, datetime, time
from pathlib import Path
from typing import Any

import anyio
import pytest
from mcp import Client, StdioServerParameters
from mcp.server.mcpserver import MCPServer
from mcp_types import CallToolResult
from pydantic import BaseModel

from delivery_contracts.source import OPERATION_DATASETS, WEEK_OPERATIONS, SourceOperation
from mcp_delivery_data import server as server_module
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.generator import DEFAULT_OUT, DEFAULT_START_DATE, build_program, snapshot
from mcp_delivery_data.server import DEVELOPMENT_SEED, SourceDataError, create_server
from mcp_delivery_data.snapshots import GeneratedProgram

PROGRAM_ID = "PRG-ERP"
STDIO_TIMEOUT_SECONDS = 60
WEEKS = range(1, 11)
SEED_DIR = DEFAULT_OUT / str(DEVELOPMENT_SEED)
ANSWER_KEY = (
    Path(__file__).resolve().parents[2] / "evals" / "answer_keys" / "42" / "answer_key.json"
)
ANSWER_KEY_MARKERS = ("storyline", "detection_week", "pareto", "cr_candidates", "bonus_at_risk")
"""Words found in the answer key and in no source data file."""

Call = tuple[str, dict[str, Any]]


def _calls(server: MCPServer, calls: Sequence[Call]) -> list[CallToolResult]:
    """Call each tool in one in-process client session and return the results in order."""

    async def run() -> list[CallToolResult]:
        async with Client(server) as client:
            return [await client.call_tool(name, arguments) for name, arguments in calls]

    return anyio.run(run)


def _call(server: MCPServer, name: str, arguments: dict[str, Any]) -> CallToolResult:
    return _calls(server, [(name, arguments)])[0]


def _text(result: CallToolResult) -> str:
    return "\n".join(getattr(block, "text", "") for block in result.content)


def _week_args(week: int, program_id: str = PROGRAM_ID) -> dict[str, Any]:
    return {"program_id": program_id, "week": week}


@pytest.fixture(scope="module")
def server() -> MCPServer:
    return create_server()


@pytest.fixture(scope="module")
def generated() -> GeneratedProgram:
    clock = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
    # Seeded, reproducible test data; not cryptography.
    return build_program(DEVELOPMENT_SEED, clock, random.Random(DEVELOPMENT_SEED))  # noqa: S311


@pytest.fixture
def data_copy(tmp_path: Path) -> Path:
    """Return a data root holding a copy of the committed seed folder."""
    root = tmp_path / "data"
    shutil.copytree(SEED_DIR, root / str(DEVELOPMENT_SEED))
    return root


def _expected(generated: GeneratedProgram, week: int) -> dict[str, Any]:
    """Return every dataset of ``week`` as the generator renders it, in JSON form."""
    view = snapshot(generated, week)
    contents: dict[str, BaseModel | tuple[BaseModel, ...]] = {
        "program": view.program,
        "workstreams": view.workstreams,
        "people": view.people,
        "work_items": view.work_items,
        "staffing": view.staffing,
        "milestones": view.milestones,
        "transcripts": view.transcripts,
        **view.finance.files(),
        **view.context.files(),
    }
    return {
        name: (
            records.model_dump(mode="json")
            if isinstance(records, BaseModel)
            else [record.model_dump(mode="json") for record in records]
        )
        for name, records in contents.items()
    }


def test_lists_the_seven_read_only_tools_and_nothing_else(server: MCPServer) -> None:
    async def run() -> tuple[Any, ...]:
        async with Client(server) as client:
            return (
                await client.list_tools(),
                await client.list_resources(),
                await client.list_resource_templates(),
                await client.list_prompts(),
            )

    tools, resources, templates, prompts = anyio.run(run)
    assert [tool.name for tool in tools.tools] == [op.value for op in SourceOperation]
    for tool in tools.tools:
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
        assert tool.annotations.idempotent_hint is True
        assert tool.annotations.open_world_hint is False
        assert tool.description
    assert resources.resources == []
    assert templates.resource_templates == []
    assert prompts.prompts == []


def test_list_programs_returns_the_served_program(
    server: MCPServer, generated: GeneratedProgram
) -> None:
    result = _call(server, "list_programs", {})
    assert not result.is_error
    program = generated.structure.program.model_dump(mode="json")
    assert result.structured_content == {"programs": [program]}
    assert set(program) == {"program_id", "name", "start_date", "weeks"}


@pytest.mark.parametrize("week", WEEKS)
def test_every_week_operation_equals_the_generator_snapshot(
    server: MCPServer, generated: GeneratedProgram, week: int
) -> None:
    expected = _expected(generated, week)
    results = _calls(server, [(op.value, _week_args(week)) for op in WEEK_OPERATIONS])
    for operation, result in zip(WEEK_OPERATIONS, results, strict=True):
        assert not result.is_error, _text(result)
        names = OPERATION_DATASETS[operation]
        assert result.structured_content == {name: expected[name] for name in names}


@pytest.mark.parametrize("week", [0, 11, -1])
def test_out_of_range_week_is_an_error_naming_the_range(server: MCPServer, week: int) -> None:
    results = _calls(server, [(op.value, _week_args(week)) for op in WEEK_OPERATIONS])
    for result in results:
        assert result.is_error
        assert result.structured_content is None
        assert "1-10" in _text(result)


@pytest.mark.parametrize("week", ["3", True, 3.5, None])
def test_week_must_be_an_integer(server: MCPServer, week: object) -> None:
    result = _call(server, "get_work_items", {"program_id": PROGRAM_ID, "week": week})
    assert result.is_error


def test_unknown_program_is_an_error_naming_the_served_program(server: MCPServer) -> None:
    results = _calls(server, [(op.value, _week_args(3, "PRG-X")) for op in WEEK_OPERATIONS])
    for result in results:
        assert result.is_error
        assert PROGRAM_ID in _text(result)
        assert "PRG-X" not in _text(result)


TRAVERSALS = (
    "../evals",
    "42/../../evals/answer_keys/42",
    "../../../evals/answer_keys/42/answer_key.json",
    str(ANSWER_KEY),
    str(ANSWER_KEY.parent),
    "answer_key.json",
    "answer_keys",
    "PRG-ERP/../../evals",
    "PRG-ERP/../PRG-ERP",
    " PRG-ERP",
    "prg-erp",
    "",
)


def test_traversal_and_answer_key_inputs_error_and_leak_nothing(server: MCPServer) -> None:
    calls: list[Call] = [
        (op.value, _week_args(week, program_id))
        for op in WEEK_OPERATIONS
        for program_id in TRAVERSALS
        for week in (3, 0)
    ]
    calls += [
        (op.value, {"program_id": PROGRAM_ID, "week": path})
        for op in WEEK_OPERATIONS
        for path in ("../evals", str(ANSWER_KEY))
    ]
    calls += [("read_answer_key", {}), ("get_answer_key", _week_args(3))]
    for result in _calls(server, calls):
        assert result.is_error
        assert result.structured_content is None
        assert not _answer_key_markers(_text(result))


def test_list_programs_ignores_a_path_argument(server: MCPServer) -> None:
    result = _call(server, "list_programs", {"path": str(ANSWER_KEY)})
    assert result.structured_content is not None
    assert list(result.structured_content) == ["programs"]
    assert not _answer_key_markers(_text(result))


def _answer_key_markers(text: str) -> list[str]:
    return [marker for marker in ANSWER_KEY_MARKERS if marker in text.lower()]


def test_answer_key_markers_are_not_in_any_served_data_file() -> None:
    key = ANSWER_KEY.read_text(encoding="utf-8").lower()
    assert all(marker in key for marker in ANSWER_KEY_MARKERS)
    for path in SEED_DIR.rglob("*.json"):
        text = path.read_text(encoding="utf-8").lower()
        assert not _answer_key_markers(text), path


def test_a_data_file_symlinked_outside_the_seed_folder_is_an_error(
    data_copy: Path, tmp_path: Path
) -> None:
    outside = tmp_path / "outside.json"
    outside.write_text('[{"secret": "outside"}]\n', encoding="utf-8")
    target = data_copy / "42" / "week-03" / "work_items.json"
    target.unlink()
    target.symlink_to(outside)
    server = create_server(data_copy)
    escaped, intact = _calls(
        server, [("get_work_items", _week_args(3)), ("get_work_items", _week_args(2))]
    )
    assert escaped.is_error
    assert "outside" not in _text(escaped)
    assert not intact.is_error


def test_a_week_folder_symlinked_outside_the_seed_folder_is_an_error(
    data_copy: Path, tmp_path: Path
) -> None:
    week_dir = data_copy / "42" / "week-04"
    moved = tmp_path / "elsewhere"
    shutil.move(week_dir, moved)
    week_dir.symlink_to(moved, target_is_directory=True)
    assert _call(create_server(data_copy), "get_staffing", _week_args(4)).is_error


def test_a_missing_data_file_is_an_error(data_copy: Path) -> None:
    (data_copy / "42" / "week-05" / "skus.json").unlink()
    result = _call(create_server(data_copy), "get_context", _week_args(5))
    assert result.is_error
    assert "skus" in _text(result)


def _tree_state(root: Path) -> dict[str, tuple[str, int]]:
    return {
        str(path.relative_to(root)): (
            hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "",
            path.stat().st_mtime_ns,
        )
        for path in sorted(root.rglob("*"))
    }


def test_reading_every_tool_leaves_the_data_tree_unchanged(data_copy: Path) -> None:
    before = _tree_state(data_copy)
    server = create_server(data_copy)
    calls: list[Call] = [("list_programs", {})]
    calls += [(op.value, _week_args(week)) for op in WEEK_OPERATIONS for week in (1, 10, 11)]
    _calls(server, calls)
    assert _tree_state(data_copy) == before


def _write(path: Path, text: str) -> None:
    path.write_text(text, encoding="utf-8")


BAD_LAYOUTS: dict[str, Callable[[Path], object]] = {
    "inside_evals": lambda root: None,
    "contains_evals": lambda root: (root / "evals").mkdir(),
    "contains_answer_key": lambda root: _write(root / "42" / "week-02" / "answer_key.json", "{}"),
    "contains_answer_key_any_case": lambda root: _write(
        root / "42" / "week-03" / "Answer_Key.json", "{}"
    ),
    "no_seed": lambda root: shutil.rmtree(root / "42"),
    "missing_week": lambda root: shutil.rmtree(root / "42" / "week-07"),
    "bad_program": lambda root: _write(root / "42" / "week-01" / "program.json", "{}\n"),
    "program_missing": lambda root: (root / "42" / "week-01" / "program.json").unlink(),
    "program_not_json": lambda root: _write(root / "42" / "week-01" / "program.json", "not json"),
}


@pytest.mark.parametrize("layout", [*BAD_LAYOUTS, "absent"])
def test_a_bad_data_root_is_refused(tmp_path: Path, layout: str) -> None:
    root = tmp_path / "evals" / "data" if layout == "inside_evals" else tmp_path / "data"
    if layout != "absent":
        shutil.copytree(SEED_DIR, root / "42")
        BAD_LAYOUTS[layout](root)
    with pytest.raises(SourceDataError):
        create_server(root)


def test_a_seed_folder_symlinked_outside_the_root_is_refused(tmp_path: Path) -> None:
    outside = tmp_path / "outside" / "42"
    shutil.copytree(SEED_DIR, outside)
    root = tmp_path / "data"
    root.mkdir()
    (root / "42").symlink_to(outside, target_is_directory=True)
    with pytest.raises(SourceDataError):
        create_server(root)


def test_stdio_client_sees_only_the_seven_read_only_tools() -> None:
    command = StdioServerParameters(command=sys.executable, args=["-m", "mcp_delivery_data.server"])

    async def run() -> tuple[Any, ...]:
        with anyio.fail_after(STDIO_TIMEOUT_SECONDS):
            async with Client(command) as client:
                return (
                    await client.list_tools(),
                    await client.list_resources(),
                    await client.list_resource_templates(),
                    await client.list_prompts(),
                )

    tools, resources, templates, prompts = anyio.run(run)
    assert sorted(tool.name for tool in tools.tools) == sorted(SourceOperation)
    for tool in tools.tools:
        assert tool.annotations is not None
        assert tool.annotations.read_only_hint is True
        assert tool.annotations.destructive_hint is False
    assert resources.resources == []
    assert templates.resource_templates == []
    assert prompts.prompts == []


def test_another_seed_is_served_from_its_own_folder(data_copy: Path) -> None:
    shutil.move(data_copy / "42", data_copy / "7")
    with pytest.raises(SourceDataError):
        create_server(data_copy)
    result = _call(create_server(data_copy, 7), "list_programs", {})
    assert not result.is_error


def test_main_serves_stdio(monkeypatch: pytest.MonkeyPatch, data_copy: Path) -> None:
    transports: list[str] = []
    monkeypatch.setattr(
        MCPServer, "run", lambda self, transport="stdio": transports.append(transport)
    )
    assert server_module.main(["--data-root", str(data_copy), "--seed", "42"]) == 0
    assert transports == ["stdio"]


def test_main_refuses_a_bad_data_root(tmp_path: Path) -> None:
    assert server_module.main(["--data-root", str(tmp_path / "missing")]) == 2


def test_main_rejects_a_negative_seed() -> None:
    with pytest.raises(SystemExit) as raised:
        server_module.main(["--seed", "-1"])
    assert raised.value.code == 2
