"""Seeded Program generator: build a Program, render weekly snapshots, write stable JSON.

Usage::

    python -m mcp_delivery_data.generator --seed 7 [--out DIR] [--start-date 2026-03-02]
        [--answer-key-out DIR]

Output lands in ``<out>/<seed>/week-01 ... week-10/``; each folder holds the Program as
known at the end of that week. The answer key is written apart, to
``<answer-key-out>/<seed>/answer_key.json`` (by default under ``evals/answer_keys``), never
into the data folder. The same seed and start date always give byte-identical files.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
from collections.abc import Sequence
from datetime import UTC, date, datetime, time
from pathlib import Path

from pydantic import BaseModel

from mcp_delivery_data.answer_key_writer import build_answer_key, save_answer_key
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.context_data import CONTEXT_FILES
from mcp_delivery_data.finance import FINANCE_FILES
from mcp_delivery_data.snapshots import GeneratedProgram, Snapshot, build_program, snapshot

__all__ = [
    "DEFAULT_ANSWER_KEY_OUT",
    "DEFAULT_OUT",
    "DEFAULT_START_DATE",
    "SNAPSHOT_FILES",
    "GeneratedProgram",
    "Snapshot",
    "build_program",
    "main",
    "snapshot",
    "write_program",
]

logger = logging.getLogger(__name__)

DEFAULT_START_DATE = date(2026, 3, 2)
"""Start date used when the CLI is given none, so runs never depend on the wall clock."""
DEFAULT_OUT = Path(__file__).resolve().parent / "data"
DEFAULT_ANSWER_KEY_OUT = Path(__file__).resolve().parents[2] / "evals" / "answer_keys"
"""The repository's ``evals/answer_keys`` folder, unreachable from the source server."""
SNAPSHOT_FILES = (
    "program",
    "workstreams",
    "people",
    "work_items",
    "staffing",
    "milestones",
    *FINANCE_FILES,
    *CONTEXT_FILES,
    "transcripts",
)
"""File names (without ``.json``) written into every week folder."""


def write_program(program: GeneratedProgram, out_root: Path) -> Path:
    """Write every weekly snapshot as stable JSON and return the seed's folder."""
    seed_dir = out_root / str(program.seed)
    for week in range(1, program.structure.program.weeks + 1):
        _write_snapshot(snapshot(program, week), seed_dir / f"week-{week:02d}")
    logger.info("Wrote %d weekly snapshots to %s", program.structure.program.weeks, seed_dir)
    return seed_dir


def _write_snapshot(view: Snapshot, folder: Path) -> None:
    """Write one week's files: program, contract and reserve are objects, the others lists."""
    folder.mkdir(parents=True, exist_ok=True)
    contents: dict[str, BaseModel | tuple[BaseModel, ...]] = {
        "program": view.program,
        "workstreams": view.workstreams,
        "people": view.people,
        "work_items": view.work_items,
        "staffing": view.staffing,
        "milestones": view.milestones,
    }
    contents.update(view.finance.files())
    contents.update(view.context.files())
    contents["transcripts"] = view.transcripts
    for name in SNAPSHOT_FILES:
        records = contents[name]
        data = (
            records.model_dump(mode="json")
            if isinstance(records, BaseModel)
            else [record.model_dump(mode="json") for record in records]
        )
        text = json.dumps(data, sort_keys=True, indent=2) + "\n"
        (folder / f"{name}.json").write_text(text, encoding="utf-8")


def _seed(text: str) -> int:
    """Parse a non-negative seed; ``Random(-n)`` would repeat ``Random(n)``."""
    value = int(text)
    if value < 0:
        msg = f"seed must be 0 or more, got {value}"
        raise argparse.ArgumentTypeError(msg)
    return value


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m mcp_delivery_data.generator",
        description="Generate a seeded synthetic Program as weekly JSON snapshots.",
    )
    parser.add_argument("--seed", type=_seed, required=True, help="seed of the Program")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output root folder")
    parser.add_argument(
        "--start-date",
        type=date.fromisoformat,
        default=DEFAULT_START_DATE,
        help="clock date; the Program starts on the Monday on or after it (YYYY-MM-DD)",
    )
    parser.add_argument(
        "--answer-key-out",
        type=Path,
        default=DEFAULT_ANSWER_KEY_OUT,
        help="answer-key root folder; the key goes to <DIR>/<seed>/answer_key.json",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the generator CLI; argparse exits with code 2 on bad input before writing."""
    args = _parser().parse_args(argv)
    seed: int = args.seed
    start: date = args.start_date
    out: Path = args.out
    key_out: Path = args.answer_key_out
    clock = FixedClock(datetime.combine(start, time(0), UTC))
    # Seeded, reproducible synthetic data; not used for anything security-related.
    rng = random.Random(seed)  # noqa: S311
    program = build_program(seed, clock, rng)
    # Build the key first, so a key failure leaves no seed folder without its key.
    key = build_answer_key(program)
    write_program(program, out)
    save_answer_key(key, seed, key_out)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
