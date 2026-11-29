"""The Client-caused delays section is present but not collected until Phase 2 (FR-17, Epic 8)."""

from __future__ import annotations

from typing import cast

from delivery_copilot.domain.report_section_client_caused_delays import SECTION
from delivery_copilot.domain.run_report import PHASE_2_TEXT, ReportInputs


def test_section_is_client_caused_delays_reading_no_source_data() -> None:
    assert SECTION.key == "client_caused_delays"
    assert SECTION.title == "Client-caused delays"
    assert SECTION.order == 810
    assert SECTION.datasets == ()


def test_section_says_phase_2_not_collected_yet() -> None:
    # The section reads nothing from its inputs, so none are needed.
    assert SECTION.build(cast("ReportInputs", None)) == {"text": PHASE_2_TEXT}
    assert PHASE_2_TEXT == "Phase 2: not collected yet"
