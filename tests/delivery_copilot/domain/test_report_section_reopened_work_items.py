"""Run Report section Reopened Work Items: delivered work opened again (FR-16 input)."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.report_section_reopened_work_items import (
    NO_REOPENED_TEXT,
    SECTION,
    ReopenedRow,
)
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage
from delivery_copilot.domain.untrusted_text import mark_untrusted

WorkItemFactory = Callable[..., WorkItem]
NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
PROGRAM = Program(program_id="PRG-ERP", name="Test Program", start_date=date(2026, 3, 2), weeks=10)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(
    config: ProgramConfig, work_items: tuple[WorkItem, ...] | None, *, program: bool = True
) -> ReportInputs:
    datasets: dict[str, ValidationResult[ContractModel]] = {}
    if program:
        datasets["program"] = ValidationResult(valid=(PROGRAM,), quarantined=())
    if work_items is not None:
        datasets["work_items"] = ValidationResult(valid=work_items, quarantined=())
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=8, datasets=datasets, gaps=())
    record = RunRecord.from_snapshot(
        run_id="08-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(record=record, snapshot=snapshot, config=config, run_cost=NO_COST)


# Any: section data is a mapping of plain values the partial reads by name.
def _data(inputs: ReportInputs) -> dict[str, Any]:
    return dict(SECTION.build(inputs))


def _history(*steps: tuple[str, str]) -> list[dict[str, str]]:
    return [{"status": status, "changed_at": f"{day}T10:00:00+00:00"} for status, day in steps]


def test_the_section_is_reopened_work_items_at_order_650() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == (
        "reopened_work_items",
        "Reopened Work Items",
        650,
    )
    assert SECTION.datasets == ("program", "work_items")


def test_a_reopened_work_item_is_a_row_with_hours_to_a_tenth(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    item = work_item(
        "FIN-1",
        workstream_id="WS-FIN",
        title="Reporting pack",
        status_history=_history(
            ("Done", "2026-04-03"),
            ("Reopened", "2026-04-06"),
            ("Done", "2026-04-17"),
            ("Reopened", "2026-04-20"),
        ),
        logged_hours=[
            {"week": 6, "person_id": "P-1", "hours": "1.25"},
            {"week": 7, "person_id": "P-1", "hours": "2"},
        ],
        acceptance_criteria=["Agreed reports"],
        description="Three more reports wanted",
    )
    data = _data(_inputs(config, (item, work_item("FIN-2"))))
    assert data["message"] is None
    assert data["rows"] == (
        ReopenedRow(
            work_item_id="FIN-1",
            workstream_id="WS-FIN",
            title="Reporting pack",
            delivered_week=5,
            reopen_weeks="6, 8",
            current_status="Reopened",
            hours_since_reopen="3.3",
            acceptance_criteria=("Agreed reports",),
            description="Three more reports wanted",
        ),
    )


def test_no_reopened_work_item_says_so(config: ProgramConfig, work_item: WorkItemFactory) -> None:
    data = _data(_inputs(config, (work_item("A-1"),)))
    assert (data["message"], data["rows"]) == (None, ())
    assert data["empty_text"] == NO_REOPENED_TEXT == "No delivered Work Item was reopened."


def test_missing_work_items_says_why(config: ProgramConfig) -> None:
    data = _data(_inputs(config, None))
    assert data["message"] == "Not listed: missing datasets: work_items"
    assert data["rows"] == ()


def test_missing_program_says_why(config: ProgramConfig, work_item: WorkItemFactory) -> None:
    data = _data(_inputs(config, (work_item("A-1"),), program=False))
    assert data["message"] == "Not listed: missing datasets: program"


def test_marked_source_text_is_shown_unwrapped(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    item = work_item(
        "FIN-1",
        title=mark_untrusted("Reporting pack"),
        status_history=_history(("Done", "2026-04-03"), ("Reopened", "2026-04-06")),
        acceptance_criteria=[mark_untrusted("Agreed reports")],
        description=mark_untrusted("Three more reports wanted"),
    )
    [row] = _data(_inputs(config, (item,)))["rows"]
    assert (row.title, row.acceptance_criteria, row.description) == (
        "Reporting pack",
        ("Agreed reports",),
        "Three more reports wanted",
    )
