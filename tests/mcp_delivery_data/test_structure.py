"""Program structure: Workstreams, people and weekly staffing."""

from __future__ import annotations

import random
from collections import Counter
from datetime import date
from decimal import Decimal

import pytest

from delivery_contracts.program import StaffingRecord
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.name_pools import COMPANY_NAMES, FIRST_NAMES, LAST_NAMES, email_for
from mcp_delivery_data.structure import (
    PEOPLE_COUNT,
    PROGRAM_WEEKS,
    WORKSTREAMS,
    ProgramStructure,
    build_structure,
    capacity_hours,
)

CALENDAR = ProgramCalendar(date(2026, 3, 2))


def _rng(seed: int) -> random.Random:
    """Return a seeded random source; reproducible test data, not cryptography."""
    return random.Random(seed)  # noqa: S311


@pytest.fixture(scope="module")
def structure() -> ProgramStructure:
    return build_structure(CALENDAR, _rng(7))


def test_four_fixed_workstreams(structure: ProgramStructure) -> None:
    ids = [workstream.workstream_id for workstream in structure.workstreams]
    assert ids == ["WS-FIN", "WS-SCM", "WS-INT", "WS-TST"]
    assert [spec.workstream_id for spec in WORKSTREAMS] == ids
    assert {ws.program_id for ws in structure.workstreams} == {structure.program.program_id}


def test_program_runs_ten_weeks_from_the_calendar_start(structure: ProgramStructure) -> None:
    assert structure.program.weeks == PROGRAM_WEEKS == 10
    assert structure.program.start_date == CALENDAR.start


def test_thirty_people_spread_over_every_workstream(structure: ProgramStructure) -> None:
    assert len(structure.people) == PEOPLE_COUNT == 30
    assert len({person.person_id for person in structure.people}) == 30
    per_workstream = Counter(structure.workstream_of.values())
    assert set(per_workstream) == {"WS-FIN", "WS-SCM", "WS-INT", "WS-TST"}
    assert min(per_workstream.values()) >= 5


def test_people_have_pool_names_companies_and_emails(structure: ProgramStructure) -> None:
    names = [person.display_name for person in structure.people]
    assert len(set(names)) == len(names)
    for person in structure.people:
        first, last = person.display_name.split(" ")
        assert first in FIRST_NAMES
        assert last in LAST_NAMES
        assert person.email == email_for(first, last)
        assert person.company in COMPANY_NAMES


def test_staffing_covers_every_person_and_week(structure: ProgramStructure) -> None:
    keys = {(record.week, record.person_id) for record in structure.staffing}
    assert len(structure.staffing) == len(keys) == 30 * 10
    for record in structure.staffing:
        assert record.workstream_id == structure.workstream_of[record.person_id]


def test_allocation_and_absence_values(structure: ProgramStructure) -> None:
    allocations = {record.allocation for record in structure.staffing}
    assert allocations <= {Decimal(1), Decimal("0.8"), Decimal("0.5")}
    absences = Counter(record.absence_days for record in structure.staffing)
    assert set(absences) <= {Decimal(day) for day in range(6)}
    assert absences[Decimal(0)] > len(structure.staffing) / 2


def test_staffing_role_matches_the_person(structure: ProgramStructure) -> None:
    roles = {person.person_id: person.role for person in structure.people}
    for record in structure.staffing:
        assert record.role == roles[record.person_id]


@pytest.mark.parametrize(
    ("allocation", "absence", "expected"),
    [("1", "0", "40"), ("0.8", "1", "25.6"), ("0.5", "5", "0"), ("0.8", "3", "12.8")],
)
def test_capacity_hours(allocation: str, absence: str, expected: str) -> None:
    record = StaffingRecord(
        week=1,
        workstream_id="WS-FIN",
        person_id="P-001",
        role="Finance Workstream Lead",
        allocation=Decimal(allocation),
        absence_days=Decimal(absence),
    )
    assert capacity_hours(record) == Decimal(expected)


def test_same_seed_same_structure() -> None:
    first = build_structure(CALENDAR, _rng(7))
    second = build_structure(CALENDAR, _rng(7))
    assert first == second


def test_different_seed_different_people() -> None:
    first = build_structure(CALENDAR, _rng(7))
    second = build_structure(CALENDAR, _rng(8))
    assert [p.display_name for p in first.people] != [p.display_name for p in second.people]
