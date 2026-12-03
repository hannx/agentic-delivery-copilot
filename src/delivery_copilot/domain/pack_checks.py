"""Client-text checks: the client-safe, number and fact-ID checks on any client text (FR-42).

:func:`check_client_text` is the one entry point for any text a client reads: the SteerCo
Pack (:func:`check_pack_draft`) and the cover message (Story 5.4) alike. It runs the three
checks on each text block and returns one :class:`TextFailure` per failing check and block;
an empty result means passed. :func:`pack_client_texts` turns a pack draft into blocks
(slide text, table cells, so-whats, presenting notes; IDs and kinds are not client text),
and :func:`text_part` says which Pack writer call wrote a block, or None for text written by
code (previous actions, the Benefits placeholder), which is never sent back for revision.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Final

from pydantic import BaseModel

from delivery_contracts.facts import FactRegistry
from delivery_contracts.signals import FactCitation
from delivery_contracts.steerco_pack import PackClaim
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.client_safe import check_client_safe
from delivery_copilot.domain.number_checks import ProseText, fact_ids_known
from delivery_copilot.domain.pack_draft import OpenItem, PackDraft, SlideKey
from delivery_copilot.domain.pack_numbers import check_numbers
from delivery_copilot.domain.pack_writer_inputs import PackPart

UNVERIFIED: Final = "unverified"
"""Starts the open item of a block still failing a check."""
NOTES: Final = "notes"
_ID_SUFFIXES: Final = ("_id", "_ids")
_NOT_TEXT: Final = frozenset({"kind"})
_CORE_FIELDS: Final = frozenset(
    {
        "executive_summary",
        "decisions_title",
        "decisions",
        "milestones",
        "risks",
        "change_requests_title",
        "change_requests",
    }
)
_REST_FIELDS: Final = frozenset({"budget", "actions_title", "next_period", "appendix"})
_CORE_NOTES: Final = frozenset(
    {
        SlideKey.COVER,
        SlideKey.AGENDA,
        SlideKey.EXECUTIVE_SUMMARY,
        SlideKey.DECISIONS,
        SlideKey.DECISION_DETAIL,
        SlideKey.MILESTONES,
        SlideKey.RISKS,
        SlideKey.CHANGE_REQUESTS,
    }
)
_REST_NOTES: Final = frozenset({SlideKey.BUDGET, SlideKey.ACTIONS, SlideKey.APPENDIX})


@dataclass(frozen=True)
class TextFailure:
    """One check failed by one client-text block.

    Attributes:
        location: Where the block is, e.g. ``notes.risks[0]``.
        result: The failed check, with its code-written detail.
    """

    location: str
    result: CheckResult


def check_client_text(
    texts: Iterable[ProseText], registry: FactRegistry
) -> tuple[TextFailure, ...]:
    """Run the client-safe, number and fact-ID checks on each block; return the failures.

    Args:
        texts: Client-text blocks, e.g. ``ProseText("cover_message.bullets[0]", text)``.
        registry: The run's Fact Registry.

    Returns:
        One failure per failed check of each block, in block order; empty when all pass.
    """
    failures: list[TextFailure] = []
    for text in texts:
        block = (text,)
        for result in (
            check_client_safe(block, registry),
            check_numbers(block, registry),
            fact_ids_known(block, registry),
        ):
            if not result.passed:
                failures.append(TextFailure(text.location, result))
    return tuple(failures)


def _join(path: str, name: str) -> str:
    return f"{path}.{name}" if path else name


def _is_text_field(name: str) -> bool:
    return not name.endswith(_ID_SUFFIXES) and name not in _NOT_TEXT


def _blocks(value: object, path: str) -> Iterator[ProseText]:
    if isinstance(value, PackClaim):
        cited = tuple(c.fact_id for c in value.citations if isinstance(c, FactCitation))
        yield ProseText(_join(path, "text"), value.text, cited)
    elif isinstance(value, str):
        yield ProseText(path, value)
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            if _is_text_field(name):
                yield from _blocks(getattr(value, name), _join(path, name))
    elif isinstance(value, tuple):
        for index, item in enumerate(value):
            yield from _blocks(item, f"{path}[{index}]")


def pack_client_texts(draft: PackDraft) -> tuple[ProseText, ...]:
    """Return the draft's client text as blocks: the pack in field order, then the notes.

    A Claim's block carries the fact IDs it cites; IDs and kinds are left out.
    """
    notes = (
        ProseText(f"{slide.location}[{index}]", sentence)
        for slide in draft.notes
        for index, sentence in enumerate(slide.sentences)
    )
    return (*_blocks(draft.pack, ""), *notes)


def check_pack_draft(draft: PackDraft, registry: FactRegistry) -> tuple[TextFailure, ...]:
    """Run :func:`check_client_text` on every client-text block of ``draft``."""
    return check_client_text(pack_client_texts(draft), registry)


def _head(path: str) -> str:
    return path.split(".", 1)[0].split("[", 1)[0]


def text_part(location: str) -> PackPart | None:
    """Return the Pack writer call that wrote the block at ``location``; None if code did."""
    head = _head(location)
    if head == NOTES:
        slide = _head(location.split(".", 1)[1]) if "." in location else ""
        if slide in _CORE_NOTES:
            return PackPart.CORE
        return PackPart.REST if slide in _REST_NOTES else None
    if head in _CORE_FIELDS:
        return PackPart.CORE
    return PackPart.REST if head in _REST_FIELDS else None


def unverified_item(failure: TextFailure, reason: str) -> OpenItem:
    """Return the open item of a block still failing a check, naming the check and why."""
    return OpenItem(failure.location, f"{UNVERIFIED}: failed {failure.result.check} ({reason})")


@dataclass(frozen=True)
class CheckedPackDraft:
    """A pack draft after the client-text checks and the revision loop.

    Attributes:
        draft: The last draft; its open items end with one ``unverified`` item per failure.
        attempts: The failures found at each attempt, the first draft first.
        revisions: Revision rounds completed.
        note: Why the loop stopped early (a failed revision call); None otherwise.
    """

    draft: PackDraft
    attempts: tuple[tuple[TextFailure, ...], ...]
    revisions: int
    note: str | None = None

    @property
    def unverified(self) -> tuple[TextFailure, ...]:
        """The failures of the last attempt: kept in the draft as unverified."""
        return self.attempts[-1] if self.attempts else ()

    @property
    def passed(self) -> bool:
        """Whether the last attempt passed every check."""
        return not self.unverified
