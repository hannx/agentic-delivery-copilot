"""Run Report section "SteerCo Pack": whether the run drafted one, and what is open in it.

The open items are those of version 1, as drafted: each placeholder, missing owner and text
that failed a check, by location and slide. ``copilot finalise`` lists what still blocks the
latest version.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.run_pack import RunPack
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

KEY: Final = "steerco_pack"
ORDER: Final = 60
NO_PACK_TEXT: Final = "This run drafted no SteerCo Pack."
DRAFTED_TEXT: Final = (
    "Version 1 of the SteerCo Pack and its cover message were drafted. This section shows the "
    "state when this run was drafted, not later edits."
)
NO_OPEN_ITEMS_TEXT: Final = "Nothing was open in version 1 when this run was drafted."


@dataclass(frozen=True)
class OpenItemRow:
    """One open item: its slide (or the cover message), location and what is open."""

    slide: str
    location: str
    text: str


def _rows(pack: RunPack) -> tuple[OpenItemRow, ...]:
    slides = pack.slides
    return tuple(
        OpenItemRow(
            slide="-" if slides is None else slides.place(item.location),
            location=item.location,
            text=item.text,
        )
        for item in pack.open_items
    )


def _build(inputs: ReportInputs) -> SectionData:
    pack = inputs.pack or RunPack()
    return {
        "status": NO_PACK_TEXT if pack.version is None else DRAFTED_TEXT,
        "notices": tuple(notice.text for notice in pack.notices),
        "rows": _rows(pack),
        "empty_text": None if pack.version is None else NO_OPEN_ITEMS_TEXT,
    }


SECTION: Final = SectionSpec(key=KEY, title="SteerCo Pack", order=ORDER, datasets=(), build=_build)
"""The SteerCo Pack section, discovered by its module name."""
