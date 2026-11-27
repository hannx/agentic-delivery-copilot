"""Seeded Program generator: build a Program, render weekly snapshots, write stable JSON.

Usage::

    python -m mcp_delivery_data.generator --seed 7 [--out DIR] [--start-date 2026-03-02]

Output lands in ``<out>/<seed>/week-01 ... week-10/``; each folder holds the Program as
known at the end of that week. The same seed and start date always give byte-identical files.
"""

from __future__ import annotations

import argparse
import json
import logging
import random
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time
from pathlib import Path

from pydantic import BaseModel

from delivery_contracts.context import Milestone
from delivery_contracts.program import Person, Program, StaffingRecord, Workstream
from delivery_contracts.work_items import WorkItem
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.clock import Clock, FixedClock
from mcp_delivery_data.context_data import (
    CONTEXT_FILES,
    ContextPlan,
    ContextSnapshot,
    link_dependencies,
    plan_context,
    render_context,
)
from mcp_delivery_data.finance import (
    FINANCE_FILES,
    FinancePlan,
    FinanceSnapshot,
    plan_finance,
    render_finance,
)
from mcp_delivery_data.milestones import MilestonePlan, forecast, plan_milestones
from mcp_delivery_data.structure import ProgramStructure, build_structure
from mcp_delivery_data.work_items import WorkItemPlan, is_known, plan_work_items, render

logger = logging.getLogger(__name__)

DEFAULT_START_DATE = date(2026, 3, 2)
"""Start date used when the CLI is given none, so runs never depend on the wall clock."""
DEFAULT_OUT = Path(__file__).resolve().parent / "data"
SNAPSHOT_FILES = (
    "program",
    "workstreams",
    "people",
    "work_items",
    "staffing",
    "milestones",
    *FINANCE_FILES,
    *CONTEXT_FILES,
)
"""File names (without ``.json``) written into every week folder."""


@dataclass(frozen=True)
class GeneratedProgram:
    """Everything generated for one seed, from which each week's snapshot is rendered."""

    seed: int
    calendar: ProgramCalendar
    structure: ProgramStructure
    work_item_plans: tuple[WorkItemPlan, ...]
    milestone_plans: tuple[MilestonePlan, ...]
    finance: FinancePlan
    context: ContextPlan


@dataclass(frozen=True)
class Snapshot:
    """The Program as known at the end of one week, records sorted by ID."""

    week: int
    program: Program
    workstreams: tuple[Workstream, ...]
    people: tuple[Person, ...]
    work_items: tuple[WorkItem, ...]
    staffing: tuple[StaffingRecord, ...]
    milestones: tuple[Milestone, ...]
    finance: FinanceSnapshot
    context: ContextSnapshot


def build_program(seed: int, clock: Clock, rng: random.Random) -> GeneratedProgram:
    """Generate a Program from a seed, an injected clock and a seeded random source."""
    calendar = ProgramCalendar.from_clock(clock)
    structure = build_structure(calendar, rng)
    plans = plan_work_items(structure, calendar, rng)
    # Finance draws come after every Story 1.3 draw; context draws come after finance.
    finance = plan_finance(structure, calendar, plans, plan_milestones(calendar), rng)
    milestones = finance.milestone_plans
    context = plan_context(structure, calendar, plans, milestones, rng)
    return GeneratedProgram(
        seed=seed,
        calendar=calendar,
        structure=structure,
        work_item_plans=plans,
        milestone_plans=milestones,
        finance=finance,
        context=context,
    )


def snapshot(program: GeneratedProgram, week: int) -> Snapshot:
    """Return the Program as known at the end of ``week``.

    Raises:
        ValueError: If ``week`` is outside the Program.
    """
    if not 1 <= week <= program.structure.program.weeks:
        msg = f"week must be within the Program (1-{program.structure.program.weeks}), got {week}"
        raise ValueError(msg)
    structure = program.structure
    plans = program.work_item_plans
    known = (render(plan, week) for plan in plans if is_known(plan, week))
    staffing = (record for record in structure.staffing if record.week <= week)
    context = render_context(program.context, week)
    return Snapshot(
        week=week,
        program=structure.program,
        workstreams=tuple(sorted(structure.workstreams, key=lambda ws: ws.workstream_id)),
        people=tuple(sorted(structure.people, key=lambda person: person.person_id)),
        work_items=link_dependencies(
            sorted(known, key=lambda item: item.work_item_id), context.dependencies
        ),
        staffing=tuple(
            sorted(staffing, key=lambda r: (r.week, r.workstream_id, r.person_id)),
        ),
        milestones=tuple(
            sorted(
                (forecast(m, plans, week) for m in program.milestone_plans),
                key=lambda milestone: milestone.milestone_id,
            )
        ),
        finance=render_finance(program.finance, week, plans),
        context=context,
    )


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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """Run the generator CLI; argparse exits with code 2 on bad input before writing."""
    args = _parser().parse_args(argv)
    seed: int = args.seed
    start: date = args.start_date
    out: Path = args.out
    clock = FixedClock(datetime.combine(start, time(0), UTC))
    # Seeded, reproducible synthetic data; not used for anything security-related.
    rng = random.Random(seed)  # noqa: S311
    write_program(build_program(seed, clock, rng), out)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main())
