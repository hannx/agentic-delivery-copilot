"""Compute step ``data_defects``: one category 7 Signal per data defect (FR-2, FR-11, G-8).

A Signal-only step. It reads the week's Work Items and the Program start date, finds the
Duplicate, Missing Estimate, due-date-past-at-creation and hours-after-close defects with
the pure rules of :mod:`delivery_copilot.domain.data_defects`, and raises one Signal per
defect, level Low (a flag only), anchored to and citing its Work Items. The description
names the defect type and Work Item IDs only: no titles, no person IDs.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Final

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.facts import FactRegistry
from delivery_contracts.program import Program
from delivery_contracts.signals import SignalProposal, WorkItemCitation
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.compute import ComputeInputs, ComputeStep
from delivery_copilot.domain.data_defects import DataDefect, find_data_defects

KEY: Final = "data_defects"
ORDER: Final = 600
DATASETS: Final = ("program", "work_items")
"""The datasets the defect rules read."""

DEFECT_LEVEL: Final = RiskLevel.LOW
"""A data defect is flagged, not scored: every defect Signal is Low."""


def describe(defect: DataDefect) -> str:
    """Return a defect's description: its type and Work Item IDs, nothing else."""
    noun = "Work Item" if len(defect.work_item_ids) == 1 else "Work Items"
    return f"{defect.defect_type.value}: {noun} {', '.join(defect.work_item_ids)}"


def _proposal(defect: DataDefect, week: int) -> SignalProposal:
    return SignalProposal(
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=defect.work_item_ids),
        citations=tuple(WorkItemCitation(work_item_id=i) for i in defect.work_item_ids),
        week=week,
        level=DEFECT_LEVEL,
        description=describe(defect),
    )


def _signals(inputs: ComputeInputs, registry: FactRegistry) -> Iterable[SignalProposal]:
    """Return one category 7 Signal per data defect of the week."""
    program = inputs.record("program", Program)
    work_items = inputs.records("work_items", WorkItem)
    defects = find_data_defects(work_items, program.start_date)
    return tuple(_proposal(defect, inputs.week) for defect in defects)


COMPUTE: Final = ComputeStep(key=KEY, order=ORDER, datasets=DATASETS, signals=_signals)
"""The data-defect compute step, discovered by its module name."""
