"""Run Report section: Loaded data, every source dataset with its record counts (NFR-5).

One row per dataset, in interface order: how many records became models, how many were
quarantined, and whether the dataset loaded in full, partly (quarantined records) or not at
all (a data gap). It reports gaps rather than being affected by them, so it declares no
datasets and is never marked incomplete.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final, Literal

from delivery_contracts.source import OPERATION_DATASETS, WEEK_OPERATIONS
from delivery_copilot.domain.run_report import (
    OPERATION_LABELS,
    ReportInputs,
    SectionData,
    SectionSpec,
)

ORDER: Final = 900


@dataclass(frozen=True)
class LoadedDatasetRow:
    """One dataset's line: counts are None when the dataset did not load."""

    dataset: str
    source: str
    valid_count: int | None
    quarantined_count: int | None
    state: Literal["Loaded", "Partial", "Missing"]


def _row(dataset: str, source: str, inputs: ReportInputs) -> LoadedDatasetRow:
    result = inputs.snapshot.datasets.get(dataset)
    if result is None:
        return LoadedDatasetRow(dataset, source, None, None, "Missing")
    state: Literal["Loaded", "Partial"] = "Partial" if result.quarantined_count else "Loaded"
    return LoadedDatasetRow(dataset, source, result.valid_count, result.quarantined_count, state)


def _build(inputs: ReportInputs) -> SectionData:
    return {
        "rows": tuple(
            _row(dataset, OPERATION_LABELS[operation], inputs)
            for operation in WEEK_OPERATIONS
            for dataset in OPERATION_DATASETS[operation]
        )
    }


SECTION: Final = SectionSpec(
    key="loaded_data",
    title="Loaded data",
    order=ORDER,
    datasets=(),
    build=_build,
)
"""The Loaded data section, discovered by its module name."""
