"""Run Report section: Client-caused delays (FR-17).

Delays caused by the client, recorded through Tech Lead Corrections (FR-6, FR-30). Its inputs
arrive in Epic 8, so in Phase 1 the section is present and says it is not collected yet. It
reads no source dataset, so no data gap marks it incomplete.
"""

from __future__ import annotations

from typing import Final

from delivery_copilot.domain.run_report import PHASE_2_TEXT, ReportInputs, SectionData, SectionSpec


def _build(inputs: ReportInputs) -> SectionData:
    return {"text": PHASE_2_TEXT}


SECTION: Final = SectionSpec(
    key="client_caused_delays", title="Client-caused delays", order=810, datasets=(), build=_build
)
"""The Client-caused delays section, discovered by its module name."""
