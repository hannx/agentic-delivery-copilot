"""Run Report section: Suspected injections in this week's source text (FR-46, AD-7).

Lists each utterance or Work Item the keyword check flagged, with its source, Speaker ID,
the matched patterns and its text. The text is source text, marked as untrusted at load: the
section unwraps it (:func:`unmark`) and the partial shows it escaped, so the DM reads what
was said. The list comes from :func:`week_injections`, the same check that raises the
Signals and writes the Error Log entries. A kind whose dataset did not load is named.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_copilot.domain.compute import ComputeInputs
from delivery_copilot.domain.injections import SuspectedInjection, week_injections
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec
from delivery_copilot.domain.untrusted_text import TRANSCRIPTS, WORK_ITEMS, unmark

KEY: Final = "injections"
ORDER: Final = 700
DATASETS: Final = (TRANSCRIPTS, WORK_ITEMS)
NO_INJECTIONS_TEXT: Final = "No suspected injection in this week's source text."
NOT_CHECKED_PREFIX: Final = "Not checked: missing datasets: "
KEYWORD_ONLY_NOTE: Final = (
    "Found by a keyword check. An injection phrased as an ordinary request is not caught here."
)
NO_SPEAKER_TEXT: Final = "-"


@dataclass(frozen=True)
class InjectionRow:
    """One flagged source text as the page shows it; ``texts`` are unwrapped source text."""

    source: str
    source_id: str
    speaker_id: str
    texts: tuple[str, ...]
    patterns: str


def _row(found: SuspectedInjection) -> InjectionRow:
    source = (
        f"Meeting Transcript {found.transcript_id}" if found.kind == "utterance" else "Work Item"
    )
    return InjectionRow(
        source=source,
        source_id=found.source_id,
        speaker_id=found.speaker_id or NO_SPEAKER_TEXT,
        texts=tuple(unmark(text) for text in found.texts),
        patterns=", ".join(found.patterns),
    )


def _build(inputs: ReportInputs) -> SectionData:
    missing = ComputeInputs(snapshot=inputs.snapshot, config=inputs.config).missing(DATASETS)
    return {
        "message": f"{NOT_CHECKED_PREFIX}{', '.join(missing)}" if missing else None,
        "note": KEYWORD_ONLY_NOTE,
        "rows": tuple(_row(found) for found in week_injections(inputs.snapshot)),
        "empty_text": NO_INJECTIONS_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY,
    title="Suspected injections",
    order=ORDER,
    datasets=DATASETS,
    build=_build,
)
"""The Suspected injections section, discovered by its module name."""
