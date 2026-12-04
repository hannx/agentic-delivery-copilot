"""SteerCo Pack versions and the edit log (FR-23, FR-26, SM-7, Story 5.6).

A :class:`PackVersion` is the pack model as it stood after one step of the DM's review:
version 1 is the Pack writer's first draft, each conversational edit makes the next. It holds
the pack, its presenting notes, the cover message and the cut slides; open items and the
fact-token check are computed again from it (:meth:`PackVersion.to_draft`). A version is the
source of truth: a .pptx is rendered from it, never read back.

The edit log has one :class:`PackEditEntry` per version, numbered 1, 2, 3 in order: who (the
Program and run), which version, a code-sanitised summary with no client text, the changed
locations, the warning kinds and the time. :class:`PackEditLog` gives the version count and
the edits per pack (SM-7); :func:`intermediate_pack_versions` names the versions Story 5.7
removes at finalisation.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Final

from pydantic import AwareDatetime, Field

from delivery_contracts.base import ContractModel, Text
from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.facts import FactRegistry
from delivery_contracts.program_config import SimpleName
from delivery_contracts.steerco_pack import SteercoPack
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_draft import (
    PackDraft,
    SlideKey,
    SlideNotes,
    check_pack_fact_tokens,
    pack_open_items,
)

FIRST_VERSION: Final = 1
FIRST_DRAFT_SUMMARY: Final = "first draft"
"""The summary of version 1 in the edit log."""

VersionNumber = Annotated[int, Field(strict=True, ge=FIRST_VERSION)]


class EditWarningKind(StrEnum):
    """What a changed block got wrong; the version is still written and the DM is told."""

    INTERNAL_FINANCIALS = "internal_financials"
    NUMBER_NOT_FROM_SOURCE = "number_not_from_source"
    UNCITED_CLAIM = "uncited_claim"
    PLACEHOLDER = "placeholder"
    TEXT_CHECK = "text_check"
    """A Citation, person, internal ID or quote check failed."""


class VersionNotes(ContractModel):
    """The presenting notes of one slide, as stored in a version (see :class:`SlideNotes`)."""

    slide: SlideKey
    sentences: Annotated[tuple[Text, ...], Field(min_length=1)]
    decision: Annotated[int, Field(strict=True, ge=0)] | None = None

    @classmethod
    def from_slide_notes(cls, notes: SlideNotes) -> VersionNotes:
        """Return ``notes`` as stored."""
        return cls(slide=notes.slide, sentences=notes.sentences, decision=notes.decision)

    def slide_notes(self) -> SlideNotes:
        """Return the stored notes as the draft holds them."""
        return SlideNotes(self.slide, self.sentences, self.decision)


class PackVersion(ContractModel):
    """One numbered version of the run's SteerCo Pack: pack, notes and cut slides.

    Attributes:
        version: The version number, from 1 (the first draft).
        pack: The structured pack.
        notes: The presenting notes, in slide order.
        cut_slides: Slides left as placeholders because the rest was not drafted.
        cover_message: The cover message's bullets, edited and finalised with the pack; None
            in a version saved without one.
    """

    version: VersionNumber
    pack: SteercoPack
    notes: tuple[VersionNotes, ...]
    cut_slides: tuple[SlideKey, ...] = ()
    cover_message: CoverMessageOutput | None = None

    @classmethod
    def from_draft(
        cls, draft: PackDraft, version: int, cover_message: CoverMessageOutput | None = None
    ) -> PackVersion:
        """Return ``draft`` as version ``version``; open items are not stored."""
        return cls(
            version=version,
            pack=draft.pack,
            notes=tuple(VersionNotes.from_slide_notes(notes) for notes in draft.notes),
            cut_slides=draft.cut_slides,
            cover_message=cover_message,
        )

    @property
    def slide_notes(self) -> tuple[SlideNotes, ...]:
        """The notes as the draft holds them."""
        return tuple(notes.slide_notes() for notes in self.notes)

    def to_draft(self, registry: FactRegistry, state: EffectiveState) -> PackDraft:
        """Return the version as a draft, its open items and fact check computed again."""
        notes = self.slide_notes
        return PackDraft(
            pack=self.pack,
            notes=notes,
            open_items=pack_open_items(self.pack, notes, registry, state),
            fact_check=check_pack_fact_tokens(self.pack, notes, registry),
            cut_slides=self.cut_slides,
        )

    def next_version(
        self,
        pack: SteercoPack,
        notes: Iterable[SlideNotes],
        cover_message: CoverMessageOutput | None = None,
    ) -> PackVersion:
        """Return the next version; the cut slides stay, and the cover message if not given."""
        return PackVersion(
            version=self.version + 1,
            pack=pack,
            notes=tuple(VersionNotes.from_slide_notes(slide) for slide in notes),
            cut_slides=self.cut_slides,
            cover_message=cover_message or self.cover_message,
        )


class PackEditEntry(ContractModel):
    """One edit-log entry: one version of a run's pack (no client text).

    Attributes:
        program_id: The Program.
        run_id: The run whose pack it is.
        version: The version this entry made.
        summary: What changed, code-sanitised: never slide text.
        locations: The changed client-text locations; none for the first draft.
        warnings: The warning kinds the changed blocks got, each once, in order.
        recorded_at: When the version was made.
    """

    program_id: SimpleName
    run_id: SimpleName
    version: VersionNumber
    summary: Text
    locations: tuple[Text, ...] = ()
    warnings: tuple[EditWarningKind, ...] = ()
    recorded_at: AwareDatetime


@dataclass(frozen=True)
class RenderedPack:
    """The files of a version a person opens: the .pptx and the cover message's text."""

    pptx: bytes
    cover_text: str


def first_version_entry(program_id: str, run_id: str, recorded_at: datetime) -> PackEditEntry:
    """Return the edit-log entry of version 1, the Pack writer's first draft."""
    return PackEditEntry(
        program_id=program_id,
        run_id=run_id,
        version=FIRST_VERSION,
        summary=FIRST_DRAFT_SUMMARY,
        recorded_at=recorded_at,
    )


@dataclass(frozen=True)
class PackEditLog:
    """The edit log of one run's pack: one entry per version, in version order.

    Raises:
        ValueError: If the entries are not numbered 1, 2, 3 in order.
    """

    entries: tuple[PackEditEntry, ...]

    def __post_init__(self) -> None:
        """Refuse a log whose versions are not 1, 2, 3, ... in order."""
        numbers = [entry.version for entry in self.entries]
        if numbers != list(range(FIRST_VERSION, len(numbers) + FIRST_VERSION)):
            msg = f"edit-log versions must be numbered 1, 2, 3 in order, not {numbers}"
            raise ValueError(msg)

    @property
    def version_count(self) -> int:
        """How many versions the pack has (SM-7)."""
        return len(self.entries)

    @property
    def edits(self) -> tuple[PackEditEntry, ...]:
        """The entries of the DM's edits: every version after the first draft."""
        return self.entries[FIRST_VERSION:]

    @property
    def edit_count(self) -> int:
        """How many edits the DM made to the pack (SM-7)."""
        return len(self.edits)

    @property
    def latest_version(self) -> int | None:
        """The latest version's number; None while the pack has no version."""
        return self.entries[-1].version if self.entries else None


def intermediate_pack_versions(log: PackEditLog) -> tuple[int, ...]:
    """Return every version but the latest: the ones Story 5.7 removes at finalisation."""
    return tuple(entry.version for entry in log.entries[:-1])
