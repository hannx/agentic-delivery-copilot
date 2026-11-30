"""Run Report section: Data defects, every category 7 Signal of the run (FR-2, FR-11).

Lists each data-quality Signal raised by code with its Signal ID, level, description and
Work Item anchors: the defects found by the ``data_defects`` compute step and any other
category 7 Signal a compute step raised (for example an unlinked contingency drawdown).
When the defect checks did not run, the section says why.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.answer_key import SignalCategory
from delivery_copilot.domain.compute import ComputeInputs
from delivery_copilot.domain.compute_data_defects import DATASETS, KEY
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

ORDER: Final = 600
NO_DEFECTS_TEXT: Final = "No data defect found by the code checks."
NOT_COMPUTED_PREFIX: Final = "Not computed: "
MISSING_PREFIX: Final = "missing datasets: "


@dataclass(frozen=True)
class DefectSignalRow:
    """One category 7 Signal as the page shows it."""

    signal_id: str
    level: str
    description: str
    work_item_ids: tuple[str, ...]


def _message(inputs: ReportInputs) -> str | None:
    """Why the defect checks did not run in full, or None when they did."""
    failure = inputs.computed.failure_of(KEY)
    if failure is not None:
        return f"{NOT_COMPUTED_PREFIX}{failure.reason}"
    missing = ComputeInputs(snapshot=inputs.snapshot, config=inputs.config).missing(DATASETS)
    if missing:
        return f"{NOT_COMPUTED_PREFIX}{MISSING_PREFIX}{', '.join(missing)}"
    return None


def _build(inputs: ReportInputs) -> SectionData:
    rows = tuple(
        DefectSignalRow(
            signal_id=signal.signal_id,
            level=signal.level.value,
            description=signal.description,
            work_item_ids=signal.anchors.work_item_ids,
        )
        for signal in inputs.computed.signals
        if signal.category is SignalCategory.DATA_QUALITY
    )
    return {"message": _message(inputs), "signals": rows, "empty_text": NO_DEFECTS_TEXT}


SECTION: Final = SectionSpec(
    key=KEY,
    title="Data defects",
    order=ORDER,
    datasets=DATASETS,
    build=_build,
)
"""The Data defects section, discovered by its module name."""
