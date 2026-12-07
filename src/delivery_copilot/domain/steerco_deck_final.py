"""The final SteerCo Pack and its send copy, built from the review deck (FR-20).

Both drop what only the DM's review needs: Citations, ``[Unverified]`` marks, review notes
with the copilot's originals, and the review tag; a Signal ID shown as a Risk ID or CR
Candidate ID becomes a short label (``R1``, ``C1``). :func:`final_deck` moves what it removed
into the slide's speaker notes: after the presenting sentences, a Sources list with each
Citation beside its text, then each label with its real ID. :func:`send_copy`, the version the
client gets, keeps the presenting sentences only: speaker notes travel with the file. The
Cover keeps its ``Confidential · Pre-read`` marking in both. :func:`pre_read_file_name` names
the send copy as the SteerCo guideline asks (section 10).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from datetime import date
from typing import Final

from delivery_copilot.domain.steerco_deck_view import (
    Cell,
    Footer,
    Paragraph,
    RunKind,
    SlideKind,
    SlideView,
    SteercoDeck,
    TextRun,
)

SOURCES: Final = "Sources:"
REVIEW_ONLY: Final = frozenset({RunKind.CITATION, RunKind.UNVERIFIED, RunKind.REVIEW_NOTE})
ID_LABELS: Final = {SlideKind.RISKS: "R", SlideKind.CHANGE_REQUESTS: "C"}
"""The slides whose first column holds IDs, and the letter of their short labels."""
_RUN: Final = re.compile(r"Weekly Run \S+, ")
"""The run a footer names as its source."""
_SIGNAL_ID: Final = re.compile(r"SIG-\d{3}-\d{3}")
PRE_READ_SUFFIX: Final = "_pre-read.pptx"


@dataclass
class _Cleaner:
    """Cleans one slide and keeps the sources it removed, each once, in slide order."""

    letter: str | None
    sources: list[str] = field(default_factory=list)
    labels: list[str] = field(default_factory=list)

    def runs(self, runs: Iterable[TextRun]) -> tuple[TextRun, ...]:
        found = tuple(runs)
        kept = tuple(run for run in found if run.kind not in REVIEW_ONLY)
        text = "".join(run.text for run in kept)
        for run in found:
            source = f"- {text}{run.text}"
            if run.kind is RunKind.CITATION and source not in self.sources:
                self.sources.append(source)
        return kept

    def paragraphs(self, paragraphs: Iterable[Paragraph]) -> tuple[Paragraph, ...]:
        return tuple(replace(p, runs=self.runs(p.runs)) for p in paragraphs)

    def row(self, row: tuple[Cell, ...]) -> tuple[Cell, ...]:
        cells = tuple(
            replace(cell, runs=self.runs(cell.runs))
            if isinstance(cell, Paragraph)
            else replace(cell, notes=())
            for cell in row
        )
        first = cells[0]
        if self.letter is None or not isinstance(first, Paragraph):
            return cells
        if not _SIGNAL_ID.fullmatch(first.text):
            return cells
        label = f"{self.letter}{len(self.labels) + 1}"
        self.labels.append(f"- {label} is {first.text}")
        return (replace(first, runs=(TextRun(RunKind.TEXT, label),)), *cells[1:])


def _clean(slide: SlideView) -> tuple[SlideView, tuple[str, ...]]:
    """The slide as the client sees it, and the sources and real IDs removed from it."""
    cleaner = _Cleaner(ID_LABELS.get(slide.kind))
    table, box = slide.table, slide.box
    cleaned = replace(
        slide,
        title=cleaner.runs(slide.title),
        body=cleaner.paragraphs(slide.body),
        table=None
        if table is None
        else replace(table, rows=tuple(cleaner.row(row) for row in table.rows)),
        box=None if box is None else replace(box, paragraphs=cleaner.paragraphs(box.paragraphs)),
        tag=None,
    )
    return cleaned, (*cleaner.sources, *cleaner.labels)


def final_deck(review: SteercoDeck) -> SteercoDeck:
    """Return the final pack: clean slides, their sources moved to the speaker notes."""
    slides: list[SlideView] = []
    for slide in review.slides:
        cleaned, removed = _clean(slide)
        sources = (SOURCES, *removed) if removed else ()
        slides.append(replace(cleaned, notes=(*slide.notes, *sources)))
    return replace(review, slides=tuple(slides))


def _without_run(footer: Footer | None) -> Footer | None:
    return None if footer is None else replace(footer, source=_RUN.sub("", footer.source))


def send_copy(review: SteercoDeck) -> SteercoDeck:
    """Return the send copy: the final slides, presenting sentences only, no run ID."""
    slides = (_clean(slide)[0] for slide in review.slides)
    return replace(
        review,
        slides=tuple(replace(slide, footer=_without_run(slide.footer)) for slide in slides),
    )


def pre_read_file_name(program_id: str, meeting_date: date) -> str:
    """Return the send copy's file name, e.g. ``PRG-ERP_SteerCo_2026-12-02_pre-read.pptx``.

    The date is the run's meeting date, never the clock's.
    """
    return f"{program_id}_SteerCo_{meeting_date.isoformat()}{PRE_READ_SUFFIX}"
