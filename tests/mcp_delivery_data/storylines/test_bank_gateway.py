"""SL-1 overtime sizing: who gets overtime, and named errors when nobody can."""

from __future__ import annotations

import random
from dataclasses import replace
from datetime import UTC, datetime, time
from decimal import Decimal

import pytest

from delivery_contracts.finance import RateCardEntry
from delivery_contracts.program import StaffingRecord
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.clock import FixedClock
from mcp_delivery_data.finance import draw_rate_card
from mcp_delivery_data.generator import DEFAULT_START_DATE
from mcp_delivery_data.storylines import StorylinePlan, plant_storylines
from mcp_delivery_data.storylines.bank_gateway import DEVELOPER_ROLE, size_overtime
from mcp_delivery_data.storylines.editing import StorylinePlantingError
from mcp_delivery_data.structure import WORKING_DAYS, ProgramStructure, build_structure
from mcp_delivery_data.work_items import plan_work_items

CLOCK = FixedClock(datetime.combine(DEFAULT_START_DATE, time(0), UTC))
SEED = 42


def _before_overtime() -> tuple[
    StorylinePlan, ProgramStructure, ProgramCalendar, tuple[RateCardEntry, ...]
]:
    """Seed 42 planted up to the rate card draw, in the generator's draw order."""
    rng = random.Random(SEED)  # noqa: S311 - seeded test data, not cryptography
    calendar = ProgramCalendar.from_clock(CLOCK)
    structure = build_structure(calendar, rng)
    plan = plant_storylines(structure, calendar, plan_work_items(structure, calendar, rng), rng)
    return plan, structure, calendar, draw_rate_card(rng, calendar.start)


def _developers(structure: ProgramStructure) -> set[str]:
    return {p.person_id for p in structure.people if p.role == DEVELOPER_ROLE}


def _absent(structure: ProgramStructure, weeks: set[int]) -> ProgramStructure:
    """The same structure with every Integration Developer absent all week in ``weeks``."""
    developers = _developers(structure)
    staffing = tuple(
        _absent_all_week(r) if r.person_id in developers and r.week in weeks else r
        for r in structure.staffing
    )
    return replace(structure, staffing=staffing)


def _absent_all_week(record: StaffingRecord) -> StaffingRecord:
    return record.model_copy(update={"absence_days": Decimal(WORKING_DAYS)})


def test_no_developers_raises_a_named_error() -> None:
    plan, structure, calendar, rate_card = _before_overtime()
    developers = _developers(structure)
    without = replace(
        structure, people=tuple(p for p in structure.people if p.person_id not in developers)
    )
    with pytest.raises(StorylinePlantingError, match="SL-1: WS-INT has no Integration Developer"):
        size_overtime(plan.work_item_plans, plan.bank_gateway, without, calendar, rate_card)


def test_a_week_with_every_developer_absent_gets_no_overtime() -> None:
    plan, structure, calendar, rate_card = _before_overtime()
    bank = plan.bank_gateway
    skipped = bank.start_week + 2
    plans = size_overtime(
        plan.work_item_plans, bank, _absent(structure, {skipped}), calendar, rate_card
    )
    developers = _developers(structure)
    before = {p.work_item_id: p for p in plan.work_item_plans}
    compared = 0
    for p in plans:
        if p.work_item_id not in bank.work_item_ids:
            continue
        old = {(e.person_id, e.week): e.hours for e in before[p.work_item_id].logged_hours}
        for entry in p.logged_hours:
            if entry.week == skipped and entry.person_id in developers:
                assert entry.hours == old.get((entry.person_id, entry.week)), p.work_item_id
                compared += 1
    assert compared > 0, "the skipped week must hold Bank Gateway hours to compare"


def test_every_developer_absent_in_every_overtime_week_raises_a_named_error() -> None:
    plan, structure, calendar, rate_card = _before_overtime()
    with pytest.raises(StorylinePlantingError, match="SL-1: no developer present"):
        size_overtime(
            plan.work_item_plans,
            plan.bank_gateway,
            _absent(structure, set(range(1, 11))),
            calendar,
            rate_card,
        )
