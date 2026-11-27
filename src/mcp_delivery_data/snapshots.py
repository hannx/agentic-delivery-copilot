"""A generated Program and its weekly snapshots, each as known at the end of its week.

:func:`build_program` runs every planning step in a fixed draw order; :func:`snapshot`
renders one week. Writing files is the generator's job (:mod:`mcp_delivery_data.generator`).
"""

from __future__ import annotations

import random
from dataclasses import dataclass

from delivery_contracts.context import Milestone
from delivery_contracts.program import Person, Program, StaffingRecord, Workstream
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.clock import Clock
from mcp_delivery_data.context_data import (
    ContextPlan,
    ContextSnapshot,
    link_dependencies,
    plan_context,
    render_context,
)
from mcp_delivery_data.finance import (
    FinancePlan,
    FinanceSnapshot,
    draw_rate_card,
    plan_finance,
    render_finance,
)
from mcp_delivery_data.milestones import MilestonePlan, forecast, plan_milestones
from mcp_delivery_data.storylines import (
    StorylinePlan,
    book_overtime,
    plant_context,
    plant_storylines,
)
from mcp_delivery_data.storylines.bank_gateway import check_overruns_covered
from mcp_delivery_data.structure import ProgramStructure, build_structure
from mcp_delivery_data.transcripts import TranscriptPlan, plan_transcripts, render_transcripts
from mcp_delivery_data.work_items import WorkItemPlan, is_known, plan_work_items, render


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
    storylines: StorylinePlan
    transcripts: TranscriptPlan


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
    transcripts: tuple[Transcript, ...] = ()
    """Every meeting held in weeks 1..``week``."""


def build_program(seed: int, clock: Clock, rng: random.Random) -> GeneratedProgram:
    """Generate a Program from a seed, an injected clock and a seeded random source.

    Raises:
        StorylinePlantingError: If a storyline or defect cannot be planted for this seed.
        TranscriptPlantingError: If a planted Transcript item has no candidate.
    """
    calendar = ProgramCalendar.from_clock(clock)
    structure = build_structure(calendar, rng)
    # Draw order: structure, Work Items, storylines, finance (rate card first), context,
    # then Transcripts last, so adding them leaves every earlier draw unchanged.
    storylines = plant_storylines(
        structure, calendar, plan_work_items(structure, calendar, rng), rng
    )
    rate_card = draw_rate_card(rng, calendar.start)
    storylines = book_overtime(storylines, structure, calendar, rate_card)
    plans = storylines.work_item_plans
    finance = plan_finance(
        structure,
        calendar,
        plans,
        plan_milestones(calendar),
        rng,
        rate_card=rate_card,
        overrun_ids=frozenset(storylines.bank_gateway.work_item_ids),
    )
    check_overruns_covered(storylines.bank_gateway, finance.contingency_drawdowns)
    milestones = finance.milestone_plans
    context = plan_context(structure, calendar, plans, milestones, rng)
    return GeneratedProgram(
        seed=seed,
        calendar=calendar,
        structure=structure,
        work_item_plans=plans,
        milestone_plans=milestones,
        finance=finance,
        context=plant_context(context, storylines, calendar),
        storylines=storylines,
        transcripts=plan_transcripts(structure, calendar, storylines, rng),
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
        transcripts=render_transcripts(program.transcripts, week),
    )
