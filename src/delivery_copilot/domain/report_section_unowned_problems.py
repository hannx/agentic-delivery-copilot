"""Run Report section: Unowned problems (FR-17).

Problems nobody owns yet; a Tech Lead's Acknowledged / Fixing button takes one off the list
(FR-30). Its inputs arrive in Epic 8, so in Phase 1 the section is present and says it is not
collected yet. It reads no source dataset, so no data gap marks it incomplete.
"""

from __future__ import annotations

from typing import Final

from delivery_copilot.domain.run_report import PHASE_2_TEXT, ReportInputs, SectionData, SectionSpec


def _build(inputs: ReportInputs) -> SectionData:
    return {"text": PHASE_2_TEXT}


SECTION: Final = SectionSpec(
    key="unowned_problems", title="Unowned problems", order=800, datasets=(), build=_build
)
"""The Unowned problems section, discovered by its module name."""
