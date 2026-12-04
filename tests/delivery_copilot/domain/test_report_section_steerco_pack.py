"""The SteerCo Pack section: drafted or not, what is missing, the open items of version 1."""

from __future__ import annotations

from types import SimpleNamespace
from typing import cast

from sample_pack_draft import sample_draft
from sample_steerco_pack import CONTEXT, sample_state

from delivery_copilot.domain.pack_draft import OpenItem
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.report_section_steerco_pack import (
    DRAFTED_TEXT,
    NO_OPEN_ITEMS_TEXT,
    NO_PACK_TEXT,
    SECTION,
    OpenItemRow,
)
from delivery_copilot.domain.run_pack import PackNotice, RunPack
from delivery_copilot.domain.run_report import ReportInputs, SectionData


def _data(pack: RunPack | None) -> SectionData:
    return SECTION.build(cast(ReportInputs, SimpleNamespace(pack=pack)))


def test_a_run_without_a_pack_says_so() -> None:
    assert _data(None)["status"] == NO_PACK_TEXT
    notice = PackNotice("SteerCo Pack", "Failed", "exit 1")
    data = _data(RunPack(notices=(notice,)))
    assert data["notices"] == ("SteerCo Pack: Failed (exit 1)",)
    assert data["empty_text"] is None


def test_the_section_reads_as_the_state_when_the_run_was_drafted() -> None:
    for text in (DRAFTED_TEXT, NO_OPEN_ITEMS_TEXT):  # the page is copied unchanged into final/
        assert "when this run was drafted" in text.lower()


def test_each_open_item_names_its_slide() -> None:
    version = PackVersion.from_draft(sample_draft(), 1)
    slides = PackSlides.of(version.pack, sample_state(), CONTEXT)
    items = (OpenItem("risks.title", "[x]"), OpenItem("cover_message.on_plan", "[y]"))
    data = _data(RunPack(version, items, slides=slides))
    assert data["status"] == DRAFTED_TEXT
    assert data["rows"] == (
        OpenItemRow("slide 10", "risks.title", "[x]"),
        OpenItemRow("cover message", "cover_message.on_plan", "[y]"),
    )
    assert _data(RunPack(version))["empty_text"] == NO_OPEN_ITEMS_TEXT
