"""Run Report section: trends of the key figures against the previous final week (FR-73).

Margin vs Plan, forecast margin, burn and the EVM figures for the Program, then burn vs plan
per Workstream: the previous final week's value, this week's and the change (this week minus
the previous, signed). Values are stored exact; they are rounded only here, for display, with
the same rules as every fact (a percent change is shown in percentage points). A figure not
defined in either week shows "Not defined" and no change.
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from delivery_contracts.facts import FactUnit
from delivery_copilot.domain.compute_finance import DATASETS
from delivery_copilot.domain.facts import format_change, format_value
from delivery_copilot.domain.history import TrendRow, key_figures, trend_rows
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

ORDER: Final = 150
NO_PREVIOUS_TEXT: Final = "No previous final week: no trends yet."
NOT_DEFINED_TEXT: Final = "Not defined"


@dataclass(frozen=True)
class TrendLine:
    """One figure as shown: previous and current text, and the change (None if not defined)."""

    label: str
    previous: str
    current: str
    change: str | None


def _text(value: Decimal | None, unit: FactUnit | None, currency: str | None) -> str:
    if value is None or unit is None:
        return NOT_DEFINED_TEXT
    return format_value(value, unit, currency).text


def _line(row: TrendRow) -> TrendLine:
    change = row.change
    return TrendLine(
        label=row.label,
        previous=_text(row.previous, row.previous_unit, row.previous_currency),
        current=_text(row.current, row.unit, row.currency),
        change=(
            None
            if change is None or row.unit is None
            else format_change(change, row.unit, row.currency)
        ),
    )


def _build(inputs: ReportInputs) -> SectionData:
    previous = inputs.history.previous
    if previous is None:
        return {"message": NO_PREVIOUS_TEXT, "comparison": None, "rows": ()}
    current = key_figures(inputs.computed.registry)
    rows = trend_rows(previous.figures, current, inputs.config.workstreams)
    return {
        "message": None,
        "comparison": (
            f"Week {inputs.record.week} against final week {previous.week} (run {previous.run_id})."
        ),
        "rows": tuple(_line(row) for row in rows),
    }


SECTION: Final = SectionSpec(
    key="trends",
    title="Trends against the previous final week",
    order=ORDER,
    datasets=DATASETS,
    build=_build,
)
"""The Trends section, discovered by its module name."""
