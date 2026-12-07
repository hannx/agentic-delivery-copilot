"""Whether the SteerCo Pack is ready to be final: every check, every failure, every fix (FR-27).

:func:`check_readiness` runs on the latest version, its notes and its cover message, skipping
text no slide shows. It returns every failure at once, in this order:

1. a ``[...]`` placeholder, a missing owner or a fact that does not resolve;
2. a failed text check (:mod:`~delivery_copilot.domain.pack_text_checks`);
3. an unverified Claim: one that states evidence with neither a Citation nor a fact. A
   proposal (an option, recommendation, mitigation, ask, so-what or next step) is the DM's
   judgment and may be uncited;
4. an Override in effect without a reason;
5. style: the FR-18 slide order, one-sentence action titles of at most 15 words, footers, and
   one to three presenting sentences per slide;
6. source and date: every slide showing a number has a footer with a source and an as-of
   date written ``DD Mon YYYY`` (SteerCo guideline);
7. the send copy's pre-read file name (guideline section 10) is file-safe;
8. a number that differs from its source, unless the DM justified exactly that difference;
9. a cover message with other figures than the Executive summary slide's.

Each failure says where it is and names the command that fixes it.
"""

from __future__ import annotations

import re
import shlex
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from delivery_copilot.domain.cover_message import (
    LOCATION,
    PLACEHOLDER_BULLETS,
    check_cover_message_matches_summary,
    cover_message_blocks,
    cover_message_open_items,
    subject_statuses,
)
from delivery_copilot.domain.number_checks import FACT_TOKEN
from delivery_copilot.domain.number_justifications import (
    NumberJustification,
    unjustified,
    version_mismatches,
)
from delivery_copilot.domain.pack_checks import pack_claims, pack_text_blocks
from delivery_copilot.domain.pack_draft import (
    LONG_TITLE,
    OpenItem,
    pack_open_items,
)
from delivery_copilot.domain.pack_numbers import NUMBER_CHECK
from delivery_copilot.domain.pack_review import PackReviewInputs, review_deck
from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.pack_text_checks import KNOWN_IDS
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.report_section_overrides import KIND_COMMANDS
from delivery_copilot.domain.steerco_deck import NO_FOOTER, DeckContext
from delivery_copilot.domain.steerco_deck_final import pre_read_file_name
from delivery_copilot.domain.steerco_deck_values import BRACKETED, MONTHS, deck_date
from delivery_copilot.domain.steerco_deck_view import (
    Paragraph,
    RagChip,
    RunKind,
    SlideKind,
    SlideView,
    SteercoDeck,
)

MAX_NOTE_SENTENCES: Final = 3
NO_NOTES: Final = frozenset({SlideKind.READ_BACK, SlideKind.DIVIDER})
"""The slides nobody presents from notes."""
DECK: Final = "deck"
STRAY_BRACKET: Final = "a stray bracket, as of an unfinished placeholder or fact token"
UNCITED: Final = "the Claim states evidence with neither a Citation nor a fact"
_EVIDENCE: Final = re.compile(
    r"(?:(?:executive_summary|appendix)\.claims\[\d+\]"
    r"|milestones\.rows\[\d+\]\.variance"
    r"|budget\.rows\[\d+\]\.figure"
    r"|(?:risks\.rows|change_requests)\[\d+\]\.description)\.text"
)
_TITLE: Final = re.compile(r"(?:^|[._])title$")
_ABBREVIATION: Final = re.compile(
    r"\b(?:vs|approx|incl|e\.g|i\.e)\.|\bno\.(?=\s*\d)", re.IGNORECASE
)
"""A full stop that ends no sentence."""
_SENTENCE_END: Final = re.compile(
    "[.!?][\"')\N{RIGHT DOUBLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}]*"
    r"\s+(?=[\"'(\u201c\u2018]*[A-Z\u00c0-\u00de\d\[$\u20ac\u00a3])|[\r\n]+(?=\S)"
)
"""Where one sentence ends and another starts."""
_DIGIT: Final = re.compile(r"\d")
_DECK_DATE: Final = re.compile(rf"\b\d{{2}} (?:{'|'.join(MONTHS)}) \d{{4}}\b")
"""A date written ``DD Mon YYYY``."""
SOURCE_PREFIX: Final = "Source: "
NO_SOURCE_DATE: Final = (
    "the slide shows a number but its footer lacks a source or an as-of date written DD Mon YYYY"
)
_FILE_SAFE: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


class ReadinessCheck(StrEnum):
    """What a readiness failure is about."""

    PLACEHOLDER = "placeholder"
    TEXT = "text check"
    UNVERIFIED = "unverified Claim"
    OVERRIDE_REASON = "Override without a reason"
    STYLE = "style"
    SOURCE_DATE = "source and date"
    PRE_READ_NAME = "pre-read file name"
    NUMBER = "number differs from its source"
    COVER_MESSAGE = "cover message"


@dataclass(frozen=True)
class ReadinessFailure:
    """One reason the pack is not ready.

    Attributes:
        check: The kind of failure.
        location: Where it is, as ``copilot edit`` and ``justify-number`` name it.
        slide: The slide's number; None for the cover message and deck-wide failures.
        detail: What is wrong, written by code.
        fix: The command that fixes it.
    """

    check: ReadinessCheck
    location: str
    slide: int | None
    detail: str
    fix: str


def _sentence_ends(text: str) -> int:
    """How many sentences end in ``text`` with another one after them."""
    return len(_SENTENCE_END.findall(_ABBREVIATION.sub(" ", text)))


def _edit_fix(context: DeckContext, location: str) -> str:
    return f'copilot edit --run {context.run_id} "<what to change> at {location}"'


def _new_run_fix(context: DeckContext) -> str:
    return (
        "this cannot be edited, start a new run of the week: "
        f"copilot run --program <program> --week {context.reporting_week}"
    )


@dataclass(frozen=True)
class _Checker:
    """The version being checked, with what it is checked with."""

    version: PackVersion
    inputs: PackReviewInputs
    slides: PackSlides

    def failure(
        self, check: ReadinessCheck, location: str, detail: str, fix: str | None = None
    ) -> ReadinessFailure:
        how = _edit_fix(self.inputs.context, location) if fix is None else fix
        return ReadinessFailure(check, location, self.slides.number(location), detail, how)

    def open_items(self) -> Iterator[OpenItem]:
        """What is open in the shown text; IDs are left to the text checks."""
        version, inputs = self.version, self.inputs
        ids = {unknown.location for unknown in inputs.unknown_ids(version)}
        for item in pack_open_items(
            version.pack, version.slide_notes, inputs.registry, inputs.state
        ):
            if item.location not in ids and self.slides.shows(item.location):
                yield item
        bullets = version.cover_message or PLACEHOLDER_BULLETS
        yield from cover_message_open_items(bullets, (), inputs.registry)

    def placeholders(self) -> Iterator[ReadinessFailure]:
        for item in self.open_items():
            if item.text != LONG_TITLE:
                yield self.failure(ReadinessCheck.PLACEHOLDER, item.location, item.text)
        version = self.version
        blocks = (
            *pack_text_blocks(version.pack, version.slide_notes),
            *cover_message_blocks(version.cover_message or PLACEHOLDER_BULLETS),
        )
        for block in blocks:
            rest = BRACKETED.sub("", FACT_TOKEN.sub("", block.text))
            if self.slides.shows(block.location) and ("[" in rest or "]" in rest):
                yield self.failure(ReadinessCheck.PLACEHOLDER, block.location, STRAY_BRACKET)

    def id_fix(self, location: str) -> str:
        """The edit to a valid ID; a new run when the run has none of that kind."""
        context = self.inputs.context
        for unknown in self.inputs.unknown_ids(self.version):
            if unknown.location == location and unknown.valid:
                ids = ", ".join(unknown.valid)
                return f'copilot edit --run {context.run_id} "<one of {ids}> at {location}"'
        return _new_run_fix(context)

    def text(self) -> Iterator[ReadinessFailure]:
        for failure in self.inputs.text_failures(self.version):
            result = failure.result
            if result.check == NUMBER_CHECK or not self.slides.shows(failure.location):
                continue
            fix = self.id_fix(failure.location) if result.check == KNOWN_IDS else None
            detail = f"{result.check}: {result.detail.removeprefix(f'{failure.location}: ')}"
            yield self.failure(ReadinessCheck.TEXT, failure.location, detail, fix)

    def unverified(self) -> Iterator[ReadinessFailure]:
        for location, claim in pack_claims(self.version.pack):
            uncited = not claim.citations and not FACT_TOKEN.search(claim.text)
            if uncited and _EVIDENCE.fullmatch(location) and self.slides.shows(location):
                yield self.failure(ReadinessCheck.UNVERIFIED, location, UNCITED)

    def override_reasons(self) -> Iterator[ReadinessFailure]:
        for entry in self.inputs.state.overridden:
            if entry.override is None or entry.override.reason.strip():
                continue
            item = entry.item
            fix = (
                f"copilot override {KIND_COMMANDS[item.kind]} --run {self.inputs.context.run_id} "
                f'--target {item.target_id} --reason "<why>", with the same value'
            )
            detail = f"the Override to {entry.value} has no reason"
            yield self.failure(ReadinessCheck.OVERRIDE_REASON, item.target_id, detail, fix)

    def style(self) -> Iterator[ReadinessFailure]:
        for item in self.open_items():
            if item.text == LONG_TITLE:
                yield self.failure(ReadinessCheck.STYLE, item.location, item.text)
        for block in pack_text_blocks(self.version.pack, ()):
            title = _TITLE.search(block.location) and self.slides.shows(block.location)
            if title and _sentence_ends(block.text):
                detail = "the action title is more than one sentence"
                yield self.failure(ReadinessCheck.STYLE, block.location, detail)
        for notes in self.version.slide_notes:
            count = sum(_sentence_ends(text) + 1 for text in notes.sentences)
            if count > MAX_NOTE_SENTENCES and self.slides.shows(notes.location):
                detail = f"{count} presenting sentences, at most {MAX_NOTE_SENTENCES}"
                yield self.failure(ReadinessCheck.STYLE, notes.location, detail)
        deck = review_deck(self.version, self.inputs)
        yield from deck_style_failures(deck, self.slides.order, self.inputs.context)

    def numbers(self, justified: Iterable[NumberJustification]) -> Iterator[ReadinessFailure]:
        found = version_mismatches(self.version, self.inputs.registry, self.slides)
        for mismatch in unjustified(found, justified):
            where, value = shlex.quote(mismatch.location), shlex.quote(mismatch.pack_value)
            fix = (
                f"{_edit_fix(self.inputs.context, mismatch.location)}, or keep it: copilot "
                f"justify-number --run {self.inputs.context.run_id} --location {where} "
                f'--value {value} --reason "<why>"'
            )
            detail = mismatch.detail.removeprefix(f"{mismatch.location}: ")
            yield self.failure(ReadinessCheck.NUMBER, mismatch.location, detail, fix)

    def cover_message(self) -> Iterator[ReadinessFailure]:
        summary, state = self.version.pack.executive_summary, self.inputs.state
        result = check_cover_message_matches_summary(
            self.version.cover_message or PLACEHOLDER_BULLETS,
            subject_statuses(summary, state),
            summary,
            state,
            self.inputs.registry,
        )
        if not result.passed:
            yield self.failure(ReadinessCheck.COVER_MESSAGE, LOCATION, result.detail)


def deck_style_failures(
    deck: SteercoDeck, order: tuple[SlideKind, ...], context: DeckContext
) -> tuple[ReadinessFailure, ...]:
    """Check what code builds: the FR-18 slide order, the footers, and that notes exist.

    Args:
        deck: The version's review deck.
        order: The slide order FR-18 asks for, drop and move rules applied.
        context: The as-of date each footer names.
    """
    found: list[tuple[str, int | None, str]] = []
    if tuple(slide.kind for slide in deck.slides) != order:
        found.append((DECK, None, "the slide order is not the standard one"))
    for page, slide in enumerate(deck.slides, start=1):
        footer = slide.footer
        if slide.kind not in NO_FOOTER and (
            footer is None
            or not footer.source.startswith("Source: ")
            or deck_date(context.as_of) not in footer.source
            or footer.page != str(page)
        ):
            detail = "the footer lacks its source, as-of date or page number"
            found.append((slide.kind.value, page, detail))
        if slide.kind not in NO_NOTES and not slide.notes:
            found.append((slide.kind.value, page, "the slide has no presenting notes"))
    fix = _new_run_fix(context)
    return tuple(
        ReadinessFailure(ReadinessCheck.STYLE, where, page, detail, fix)
        for where, page, detail in found
    )


def _shown_text(slide: SlideView) -> Iterator[str]:
    """The slide's visible text above the footer: title, body, table and box."""
    yield from (run.text for run in slide.title)
    paragraphs: list[Paragraph] = [*slide.body, *(slide.box.paragraphs if slide.box else ())]
    if slide.table is not None:
        yield from slide.table.header
        for row in slide.table.rows:
            for cell in row:
                if isinstance(cell, RagChip):
                    yield cell.label
                else:
                    paragraphs.append(cell)
    for paragraph in paragraphs:
        yield from (run.text for run in paragraph.runs if run.kind is not RunKind.CITATION)


def _has_source_and_date(slide: SlideView) -> bool:
    footer = slide.footer
    if footer is None or not footer.source.startswith(SOURCE_PREFIX):
        return False
    source = footer.source.removeprefix(SOURCE_PREFIX)
    return bool(_DECK_DATE.search(source)) and bool(_DECK_DATE.sub("", source).strip(" ,"))


def source_date_failures(deck: SteercoDeck, context: DeckContext) -> tuple[ReadinessFailure, ...]:
    """Every slide that shows a number without a source and a ``DD Mon YYYY`` as-of date.

    The Cover is left out: its date and week number are the meeting's, not Program data,
    and the visual standard gives it no footer. Citation runs are labels, not figures.

    Args:
        deck: The version's review deck.
        context: The run whose new run fixes a footer (code builds every footer).
    """
    fix = _new_run_fix(context)
    return tuple(
        ReadinessFailure(ReadinessCheck.SOURCE_DATE, slide.kind.value, page, NO_SOURCE_DATE, fix)
        for page, slide in enumerate(deck.slides, start=1)
        if slide.kind is not SlideKind.COVER
        and any(_DIGIT.search(text) for text in _shown_text(slide))
        and not _has_source_and_date(slide)
    )


def pre_read_name_failures(context: DeckContext) -> tuple[ReadinessFailure, ...]:
    """A failure when the send copy's pre-read file name is not file-safe."""
    name = pre_read_file_name(context.program_id, context.meeting_date)
    if _FILE_SAFE.fullmatch(name):
        return ()
    detail = f"the pre-read file name {name!r} is not file-safe"
    fix = (
        f"give the Program an ID of letters, digits, - and _ in "
        f"config/programs/<program>.toml, then start a new run of week {context.reporting_week}"
    )
    return (ReadinessFailure(ReadinessCheck.PRE_READ_NAME, DECK, None, detail, fix),)


def check_readiness(
    version: PackVersion,
    inputs: PackReviewInputs,
    justifications: Iterable[NumberJustification] = (),
) -> tuple[ReadinessFailure, ...]:
    """Return every reason ``version`` cannot be final; empty when it is ready.

    Args:
        version: The pack's latest version.
        inputs: The run's effective state, records and dates.
        justifications: The numbers the DM justified.
    """
    checker = _Checker(version, inputs, inputs.slides(version))
    return (
        *checker.placeholders(),
        *checker.text(),
        *checker.unverified(),
        *checker.override_reasons(),
        *checker.style(),
        *source_date_failures(review_deck(version, inputs), inputs.context),
        *pre_read_name_failures(inputs.context),
        *checker.numbers(justifications),
        *checker.cover_message(),
    )


def _place(failure: ReadinessFailure) -> str:
    return (
        failure.location if failure.slide is None else f"slide {failure.slide}, {failure.location}"
    )


def readiness_message(run_id: str, failures: tuple[ReadinessFailure, ...]) -> str:
    """Return the refusal: every failure with its place and its fix."""
    count = f"{len(failures)} readiness check{'' if len(failures) == 1 else 's'} failed"
    lines = [f"run {run_id} is not ready: {count}; nothing was written or deleted"]
    lines += [f"- {_place(f)}: {f.check.value}: {f.detail}\n  Fix: {f.fix}" for f in failures]
    return "\n".join(lines)
