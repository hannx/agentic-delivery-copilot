"""Program, Workstream, Person and staffing models."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.program import Person, Program, StaffingRecord, Workstream


def _staffing(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "week": 1,
        "workstream_id": "WS-INT",
        "person_id": "P-007",
        "role": "Integration Developer",
        "allocation": "0.8",
        "absence_days": "1",
    }
    return record | overrides


def test_program_workstream_and_person_parse() -> None:
    program = Program.model_validate(
        {"program_id": "PRG-01", "name": "Northwind ERP", "start_date": "2026-03-02", "weeks": 10}
    )
    workstream = Workstream.model_validate(
        {"workstream_id": "WS-INT", "program_id": "PRG-01", "name": "Integrations"}
    )
    person = Person.model_validate(
        {"person_id": "P-007", "display_name": "Alex Example", "role": "Tech Lead"}
    )

    assert program.start_date == date(2026, 3, 2)
    assert workstream.workstream_id == "WS-INT"
    assert person.role == "Tech Lead"


def test_program_needs_at_least_one_week() -> None:
    with pytest.raises(ValidationError):
        Program.model_validate(
            {
                "program_id": "PRG-01",
                "name": "Northwind ERP",
                "start_date": "2026-03-02",
                "weeks": 0,
            }
        )


def test_staffing_record_parses_allocation_and_absence_as_decimal() -> None:
    record = StaffingRecord.model_validate(_staffing())
    assert record.allocation == Decimal("0.8")
    assert record.absence_days == Decimal(1)


@pytest.mark.parametrize(
    "overrides",
    [
        {"allocation": "1.2"},
        {"allocation": "-0.1"},
        {"allocation": 0.5},
        {"allocation": True},
        {"absence_days": -1},
        {"absence_days": 1.5},
        {"absence_days": False},
        {"week": 0},
        {"week": True},
    ],
)
def test_staffing_record_rejects_out_of_range_values(overrides: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        StaffingRecord.model_validate(_staffing(**overrides))


def test_person_display_name_must_not_be_empty() -> None:
    with pytest.raises(ValidationError):
        Person.model_validate({"person_id": "P-007", "display_name": "", "role": "Tech Lead"})


@pytest.mark.parametrize("bad_weeks", [True, 10.0, "10"])
def test_program_weeks_is_a_strict_integer_count(bad_weeks: object) -> None:
    with pytest.raises(ValidationError):
        Program.model_validate(
            {
                "program_id": "PRG-01",
                "name": "Northwind ERP",
                "start_date": "2026-03-02",
                "weeks": bad_weeks,
            }
        )


def test_person_display_name_must_not_be_blank() -> None:
    with pytest.raises(ValidationError):
        Person.model_validate({"person_id": "P-007", "display_name": "  ", "role": "Tech Lead"})


def test_absence_days_are_capped_at_the_days_of_a_week() -> None:
    assert StaffingRecord.model_validate(_staffing(absence_days="7")).absence_days == Decimal(7)
    with pytest.raises(ValidationError):
        StaffingRecord.model_validate(_staffing(absence_days="7.01"))


def test_person_email_and_company_are_optional() -> None:
    person = Person.model_validate(
        {"person_id": "P-007", "display_name": "Alex Example", "role": "Tech Lead"}
    )
    assert person.email is None
    assert person.company is None


def test_person_carries_email_and_company() -> None:
    person = Person.model_validate(
        {
            "person_id": "P-007",
            "display_name": "Alex Example",
            "role": "Tech Lead",
            "email": "alex.example@example.com",
            "company": "Example Partners",
        }
    )
    assert person.email == "alex.example@example.com"
    assert person.company == "Example Partners"


@pytest.mark.parametrize(
    "bad_email",
    ["", "alex.example", "alex@example", "alex @example.com", "@example.com", "a@..c"],
)
def test_person_email_must_look_like_an_address(bad_email: str) -> None:
    with pytest.raises(ValidationError):
        Person.model_validate(
            {
                "person_id": "P-007",
                "display_name": "Alex Example",
                "role": "Tech Lead",
                "email": bad_email,
            }
        )


def test_person_company_must_not_be_blank() -> None:
    with pytest.raises(ValidationError):
        Person.model_validate(
            {
                "person_id": "P-007",
                "display_name": "Alex Example",
                "role": "Tech Lead",
                "company": " ",
            }
        )
