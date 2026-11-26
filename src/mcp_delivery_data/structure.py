"""Program structure: the Program, its four Workstreams, 30 people and weekly staffing."""

from __future__ import annotations

import random
from dataclasses import dataclass
from decimal import Decimal

from delivery_contracts.program import Person, Program, StaffingRecord, Workstream
from mcp_delivery_data.calendar import ProgramCalendar
from mcp_delivery_data.name_pools import COMPANY_NAMES, FIRST_NAMES, LAST_NAMES, email_for

PROGRAM_ID = "PRG-ERP"
PROGRAM_WEEKS = 10
PEOPLE_COUNT = 30

HOURS_PER_WEEK = Decimal(40)
WORKING_DAYS = 5
"""Working days in a week; absence days reduce capacity by one fifth each."""

ALLOCATIONS: tuple[Decimal, ...] = (Decimal(1), Decimal("0.8"), Decimal("0.5"))
ALLOCATION_WEIGHTS: tuple[int, ...] = (6, 3, 1)
ABSENCE_CHANCE = 0.12
"""Chance that a person is absent at all in a given week; most weeks have no absence."""
MAX_ABSENCE_DAYS = 5

CLIENT_ROLES = frozenset({"Process Owner", "UAT Coordinator"})
"""Roles staffed by the client company; everyone else comes from a partner."""


@dataclass(frozen=True)
class WorkstreamSpec:
    """Fixed definition of a Workstream: ID, name, Work Item prefix and team roles."""

    workstream_id: str
    name: str
    prefix: str
    roles: tuple[str, ...]


WORKSTREAMS: tuple[WorkstreamSpec, ...] = (
    WorkstreamSpec(
        "WS-FIN",
        "Finance",
        "FIN",
        (
            "Workstream Lead",
            "Process Owner",
            "Functional Consultant",
            "Functional Consultant",
            "Functional Consultant",
            "Business Analyst",
            "ERP Developer",
            "ERP Developer",
        ),
    ),
    WorkstreamSpec(
        "WS-SCM",
        "Supply Chain",
        "SCM",
        (
            "Workstream Lead",
            "Process Owner",
            "Functional Consultant",
            "Functional Consultant",
            "Functional Consultant",
            "Business Analyst",
            "ERP Developer",
            "Data Analyst",
        ),
    ),
    WorkstreamSpec(
        "WS-INT",
        "Integrations",
        "INT",
        (
            "Workstream Lead",
            "Integration Architect",
            "Integration Developer",
            "Integration Developer",
            "Integration Developer",
            "Integration Developer",
            "Data Migration Specialist",
            "Platform Engineer",
        ),
    ),
    WorkstreamSpec(
        "WS-TST",
        "Testing",
        "TST",
        (
            "Test Lead",
            "Test Analyst",
            "Test Analyst",
            "Test Automation Engineer",
            "Test Automation Engineer",
            "UAT Coordinator",
        ),
    ),
)
"""The four Workstreams, in a fixed order; their roles add up to :data:`PEOPLE_COUNT`."""


@dataclass(frozen=True)
class ProgramStructure:
    """The Program, its Workstreams, people and staffing for every week."""

    program: Program
    workstreams: tuple[Workstream, ...]
    people: tuple[Person, ...]
    workstream_of: dict[str, str]
    staffing: tuple[StaffingRecord, ...]


@dataclass(frozen=True)
class _Companies:
    client: str
    delivery_partner: str
    testing_partner: str

    def for_role(self, workstream_id: str, role: str) -> str:
        if role in CLIENT_ROLES:
            return self.client
        return self.testing_partner if workstream_id == "WS-TST" else self.delivery_partner


def capacity_hours(record: StaffingRecord) -> Decimal:
    """Return the hours a staffing record makes available: 40 x allocation x days present / 5."""
    days_present = WORKING_DAYS - record.absence_days
    return HOURS_PER_WEEK * record.allocation * days_present / WORKING_DAYS


def build_structure(calendar: ProgramCalendar, rng: random.Random) -> ProgramStructure:
    """Build the Program structure from a calendar and a seeded random source."""
    client, delivery_partner, testing_partner = rng.sample(COMPANY_NAMES, 3)
    companies = _Companies(client, delivery_partner, testing_partner)
    program = Program(
        program_id=PROGRAM_ID,
        name=f"{client} ERP Rollout",
        start_date=calendar.start,
        weeks=PROGRAM_WEEKS,
    )
    workstreams = tuple(
        Workstream(workstream_id=spec.workstream_id, program_id=PROGRAM_ID, name=spec.name)
        for spec in WORKSTREAMS
    )
    people, workstream_of = _build_people(rng, companies)
    staffing = _build_staffing(rng, people, workstream_of)
    return ProgramStructure(program, workstreams, people, workstream_of, staffing)


def _build_people(
    rng: random.Random, companies: _Companies
) -> tuple[tuple[Person, ...], dict[str, str]]:
    """Give each Workstream role a fictional person with a unique name and email."""
    slots = [(spec.workstream_id, role) for spec in WORKSTREAMS for role in spec.roles]
    firsts = rng.sample(FIRST_NAMES, len(slots))
    lasts = rng.sample(LAST_NAMES, len(slots))
    people: list[Person] = []
    workstream_of: dict[str, str] = {}
    for number, ((workstream_id, role), first, last) in enumerate(
        zip(slots, firsts, lasts, strict=True), start=1
    ):
        person_id = f"P-{number:03d}"
        people.append(
            Person(
                person_id=person_id,
                display_name=f"{first} {last}",
                role=role,
                email=email_for(first, last),
                company=companies.for_role(workstream_id, role),
            )
        )
        workstream_of[person_id] = workstream_id
    return tuple(people), workstream_of


def _build_staffing(
    rng: random.Random, people: tuple[Person, ...], workstream_of: dict[str, str]
) -> tuple[StaffingRecord, ...]:
    """Give every person one allocation for the Program and a few absence days per week."""
    records: list[StaffingRecord] = []
    for person in people:
        allocation = rng.choices(ALLOCATIONS, weights=ALLOCATION_WEIGHTS)[0]
        for week in range(1, PROGRAM_WEEKS + 1):
            absent = rng.random() < ABSENCE_CHANCE
            absence = rng.randint(1, MAX_ABSENCE_DAYS) if absent else 0
            records.append(
                StaffingRecord(
                    week=week,
                    workstream_id=workstream_of[person.person_id],
                    person_id=person.person_id,
                    role=person.role,
                    allocation=allocation,
                    absence_days=Decimal(absence),
                )
            )
    return tuple(records)
