"""Program structure and staffing: Program, Workstream, Person and StaffingRecord."""

from __future__ import annotations

from datetime import date
from typing import Annotated

from pydantic import Field, StringConstraints

from delivery_contracts.base import ContractModel, ExactDecimal, SourceId, Text, Week, WeekCount

DAYS_PER_WEEK = 7
"""Upper bound of absence days in one week."""

Email = Annotated[str, StringConstraints(pattern=r"^[^@\s]+@[^@\s.]+(\.[^@\s.]+)+$")]
"""An email address: one ``@``, a dotted domain and no whitespace."""


class Program(ContractModel):
    """The delivery Program the copilot reads."""

    program_id: SourceId
    name: Text
    start_date: date
    weeks: WeekCount


class Workstream(ContractModel):
    """A Workstream of the Program, such as Integrations or Data Migration."""

    workstream_id: SourceId
    program_id: SourceId
    name: Text


class Person(ContractModel):
    """A fictional team member who owns Work Items or speaks in Transcripts."""

    person_id: SourceId
    display_name: Text
    role: Text
    email: Email | None = None
    company: Text | None = None


class StaffingRecord(ContractModel):
    """One person's allocation to a Workstream in one week."""

    week: Week
    workstream_id: SourceId
    person_id: SourceId
    role: Text
    allocation: Annotated[ExactDecimal, Field(ge=0, le=1)]
    absence_days: Annotated[ExactDecimal, Field(ge=0, le=DAYS_PER_WEEK)]
