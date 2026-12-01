"""Run Report section: Reopened Work Items, delivered work opened again (FR-16 input).

Lists each delivered Work Item that was reopened, with its delivered and reopen weeks,
current status, hours logged since the first reopen, acceptance criteria and description
(what changed). The list is built by :func:`reopened_work_items` on the loaded week, the
same pure function later scope analysis calls. Titles, criteria and descriptions are source
text, marked as untrusted at load: the section unwraps them (:func:`unmark`) and the partial
shows them escaped. When the week's data is missing, the section says why.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from delivery_contracts.program import Program
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.compute import ComputeInputs
from delivery_copilot.domain.data_defects import ReopenedWorkItem, reopened_work_items
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec
from delivery_copilot.domain.untrusted_text import unmark

KEY: Final = "reopened_work_items"
ORDER: Final = 650
DATASETS: Final = ("program", "work_items")
NO_REOPENED_TEXT: Final = "No delivered Work Item was reopened."
NOT_LISTED_PREFIX: Final = "Not listed: missing datasets: "
HOURS_QUANTUM: Final = Decimal("0.1")
"""Hours are shown to one decimal place, rounded half up."""


@dataclass(frozen=True)
class ReopenedRow:
    """One reopened Work Item as the page shows it; numbers already rounded for display."""

    work_item_id: str
    workstream_id: str
    title: str
    delivered_week: int
    reopen_weeks: str
    current_status: str
    hours_since_reopen: str
    acceptance_criteria: tuple[str, ...]
    description: str | None


def _row(item: ReopenedWorkItem) -> ReopenedRow:
    hours = item.hours_since_reopen.quantize(HOURS_QUANTUM, rounding=ROUND_HALF_UP)
    return ReopenedRow(
        work_item_id=item.work_item_id,
        workstream_id=item.workstream_id,
        title=unmark(item.title),
        delivered_week=item.delivered_week,
        reopen_weeks=", ".join(str(week) for week in item.reopen_weeks),
        current_status=item.current_status.value,
        hours_since_reopen=str(hours),
        acceptance_criteria=tuple(unmark(criterion) for criterion in item.acceptance_criteria),
        description=None if item.description is None else unmark(item.description),
    )


def _build(inputs: ReportInputs) -> SectionData:
    week = ComputeInputs(snapshot=inputs.snapshot, config=inputs.config)
    missing = week.missing(DATASETS)
    if missing:
        message = f"{NOT_LISTED_PREFIX}{', '.join(missing)}"
        return {"message": message, "rows": (), "empty_text": NO_REOPENED_TEXT}
    program = week.record("program", Program)
    listed = reopened_work_items(week.records("work_items", WorkItem), program.start_date)
    return {
        "message": None,
        "rows": tuple(_row(item) for item in listed),
        "empty_text": NO_REOPENED_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY,
    title="Reopened Work Items",
    order=ORDER,
    datasets=DATASETS,
    build=_build,
)
"""The Reopened Work Items section, discovered by its module name."""
