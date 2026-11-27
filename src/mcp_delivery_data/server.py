"""Read-only MCP server over one seed's committed weekly snapshots (FR-8, NFR-1, AD-3).

Usage::

    python -m mcp_delivery_data.server [--data-root DIR] [--seed 42]

The server speaks MCP over stdio and offers only the read operations of
:mod:`delivery_contracts.source`, as tools keyed by Program ID and week. It offers no
resources, resource templates, prompts or write operations, and never writes a file.

No caller string becomes a path: the Program ID is matched against the one served Program,
the week is an integer checked against the Program's weeks, and file names come from
:data:`~delivery_contracts.source.OPERATION_DATASETS`. Every file is checked to resolve inside
the seed folder before it is read. A data root inside an ``evals`` folder, or with an
``evals`` folder or ``answer_key.json`` directly in it or anywhere in the served seed folder
(names compared case-insensitively), is refused, so the answer key stays out of reach (FR-7).
"""

from __future__ import annotations

import argparse
import json
import logging
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Annotated, Any

from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations
from pydantic import Field, ValidationError

from delivery_contracts.program import Program
from delivery_contracts.source import (
    OPERATION_DATASETS,
    PROGRAMS_DATASET,
    SourceOperation,
)
from mcp_delivery_data.generator import DEFAULT_OUT

__all__ = ["DEFAULT_DATA_ROOT", "DEVELOPMENT_SEED", "SourceDataError", "create_server", "main"]

logger = logging.getLogger(__name__)

DEVELOPMENT_SEED = 42
"""Seed of the committed development Program, served by default."""
DEFAULT_DATA_ROOT = DEFAULT_OUT
"""The generator's default output root, which holds the committed seed folder."""
SERVER_NAME = "mcp-delivery-data"
EVALS_FOLDER = "evals"
ANSWER_KEY_FILE = "answer_key.json"
PROGRAM_FILE = "program"
FIRST_WEEK = 1
EXIT_BAD_DATA = 2
"""Exit code of :func:`main` when the data root is refused, as argparse uses for bad input."""

READ_ONLY = ToolAnnotations(
    read_only_hint=True,
    destructive_hint=False,
    idempotent_hint=True,
    open_world_hint=False,
)
"""Annotations of every tool: reads only, changes nothing, closed world."""

ProgramId = Annotated[str, Field(description="Program ID, as returned by list_programs.")]
WeekNumber = Annotated[
    int, Field(strict=True, description="Program week, 1 to the Program's number of weeks.")
]
# Any: a reply holds parsed JSON (objects, lists, strings, numbers), keyed by dataset name.
Reply = dict[str, Any]

TOOL_DESCRIPTIONS: dict[SourceOperation, str] = {
    SourceOperation.LIST_PROGRAMS: "List the Programs this source serves.",
    SourceOperation.GET_PROGRAM: "Program, Workstreams and People as known at the end of a week.",
    SourceOperation.GET_WORK_ITEMS: "Work Items as known at the end of a week.",
    SourceOperation.GET_STAFFING: "Staffing records of weeks 1 to the given week.",
    SourceOperation.GET_FINANCE: (
        "Contract, rate card, budgets, planned value, contingency, milestone payments and "
        "approved change requests as known at the end of a week."
    ),
    SourceOperation.GET_CONTEXT: (
        "Milestones, Master Data tables, SKUs, UAT scenarios, Assumptions and Dependencies "
        "as known at the end of a week."
    ),
    SourceOperation.GET_TRANSCRIPTS: "Meeting Transcripts of weeks 1 to the given week.",
}


class SourceDataError(Exception):
    """The data root cannot be served: missing, incomplete, or within reach of the answer key."""


class _SeedData:
    """Reads one seed's weekly snapshot files, refusing anything outside the seed folder."""

    def __init__(self, data_root: Path, seed: int) -> None:
        """Check the data root and load the served Program.

        Raises:
            SourceDataError: If the root or seed folder is unusable or near the answer key.
        """
        root = _checked_root(data_root)
        self.seed_dir = (root / str(seed)).resolve()
        if seed < 0 or not self.seed_dir.is_dir() or not self.seed_dir.is_relative_to(root):
            msg = f"no data for seed {seed} under {root}"
            raise SourceDataError(msg)
        _refuse_answer_key(self.seed_dir.rglob("*"), root)
        try:
            self.program = Program.model_validate(self._load(FIRST_WEEK, PROGRAM_FILE))
        except (ToolError, ValidationError) as error:
            msg = f"seed {seed} has no valid {PROGRAM_FILE}.json in week {FIRST_WEEK}"
            raise SourceDataError(msg) from error
        missing = [
            week for week in self._weeks() if not (self.seed_dir / _week_folder(week)).is_dir()
        ]
        if missing:
            msg = f"seed {seed} is missing week folders {missing}"
            raise SourceDataError(msg)

    def _weeks(self) -> range:
        return range(FIRST_WEEK, self.program.weeks + 1)

    def check(self, program_id: str, week: int) -> None:
        """Refuse any Program ID but the served one and any week outside the Program.

        Raises:
            ToolError: If the Program ID or week is not served.
        """
        if program_id != self.program.program_id:
            # The caller's text is not echoed back.
            msg = f"Unknown Program ID; this source serves {self.program.program_id}"
            raise ToolError(msg)
        if week not in self._weeks():
            msg = f"week must be within the Program ({FIRST_WEEK}-{self.program.weeks})"
            raise ToolError(msg)

    def read(self, program_id: str, week: int, names: Sequence[str]) -> Reply:
        """Return each named dataset of one week, keyed by name.

        Raises:
            ToolError: If the request is not served or a file is missing or escapes the seed.
        """
        self.check(program_id, week)
        return {name: self._load(week, name) for name in names}

    # Any: parsed JSON of a data file.
    def _load(self, week: int, name: str) -> Any:
        path = (self.seed_dir / _week_folder(week) / f"{name}.json").resolve()
        if not path.is_relative_to(self.seed_dir):
            logger.warning("Refused %s of week %d: it resolves outside the seed folder", name, week)
            msg = f"{name} of week {week} is not available"
            raise ToolError(msg)
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            logger.warning("Cannot read %s of week %d: %s", name, week, type(error).__name__)
            msg = f"{name} of week {week} is not available"
            raise ToolError(msg) from error


def _week_folder(week: int) -> str:
    return f"week-{week:02d}"


def _checked_root(data_root: Path) -> Path:
    """Resolve the data root and refuse one that is missing or near the answer key.

    Only the root's direct children are scanned here; the served seed folder is scanned
    recursively once it is known, so other seeds under the root are never walked. Names are
    compared case-insensitively, as on macOS's default filesystem.

    Raises:
        SourceDataError: If the root is not a folder, sits inside an ``evals`` folder, or
            directly holds an ``evals`` folder or an ``answer_key.json``.
    """
    root = data_root.resolve()
    if not root.is_dir():
        msg = f"data root {root} is not a folder"
        raise SourceDataError(msg)
    if EVALS_FOLDER in (part.casefold() for part in root.parts):
        msg = f"data root {root} sits inside an {EVALS_FOLDER} folder"
        raise SourceDataError(msg)
    _refuse_answer_key(root.iterdir(), root)
    return root


def _refuse_answer_key(paths: Iterable[Path], root: Path) -> None:
    """Refuse the data root if any path is an ``evals`` folder or an ``answer_key.json``.

    Raises:
        SourceDataError: If one of ``paths`` is named like the answer key or its folder.
    """
    for path in paths:
        name = path.name.casefold()
        if name == ANSWER_KEY_FILE or (name == EVALS_FOLDER and path.is_dir()):
            msg = f"data root {root} holds {path.relative_to(root)}"
            raise SourceDataError(msg)


def _week_tool(
    data: _SeedData, operation: SourceOperation
) -> Callable[[ProgramId, WeekNumber], Reply]:
    names = OPERATION_DATASETS[operation]

    def tool(program_id: ProgramId, week: WeekNumber) -> Reply:
        return data.read(program_id, week, names)

    tool.__name__ = operation.value
    return tool


def create_server(data_root: Path = DEFAULT_DATA_ROOT, seed: int = DEVELOPMENT_SEED) -> MCPServer:
    """Return a read-only MCP server over the snapshots of ``seed`` under ``data_root``.

    Raises:
        SourceDataError: If the data root or seed folder cannot be served.
    """
    data = _SeedData(data_root, seed)
    server: MCPServer = MCPServer(
        SERVER_NAME,
        instructions="Read-only synthetic Program data, keyed by Program ID and week.",
    )

    def list_programs() -> Reply:
        return {PROGRAMS_DATASET: [data.program.model_dump(mode="json")]}

    server.add_tool(
        list_programs,
        name=SourceOperation.LIST_PROGRAMS.value,
        description=TOOL_DESCRIPTIONS[SourceOperation.LIST_PROGRAMS],
        annotations=READ_ONLY,
    )
    for operation in OPERATION_DATASETS:
        server.add_tool(
            _week_tool(data, operation),
            name=operation.value,
            description=TOOL_DESCRIPTIONS[operation],
            annotations=READ_ONLY,
        )
    logger.info("Serving seed %d (%s) from %s", seed, data.program.program_id, data.seed_dir)
    return server


def _seed(text: str) -> int:
    value = int(text)
    if value < 0:
        msg = f"seed must be 0 or more, got {value}"
        raise argparse.ArgumentTypeError(msg)
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m mcp_delivery_data.server",
        description="Serve one seed's synthetic Program read-only over MCP (stdio).",
    )
    parser.add_argument(
        "--data-root", type=Path, default=DEFAULT_DATA_ROOT, help="generator output root"
    )
    parser.add_argument("--seed", type=_seed, default=DEVELOPMENT_SEED, help="seed to serve")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the server over stdio until the client disconnects.

    Returns:
        0 after a clean shutdown, 2 if the data root is refused (nothing is served).
    """
    args = _parser().parse_args(argv)
    data_root: Path = args.data_root
    seed: int = args.seed
    try:
        server = create_server(data_root, seed)
    except SourceDataError as error:
        logger.error("Cannot serve: %s", error)
        return EXIT_BAD_DATA
    server.run("stdio")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
