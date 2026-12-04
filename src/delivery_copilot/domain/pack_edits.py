"""A conversational edit of the SteerCo Pack, applied by code (FR-23, FR-26).

``copilot edit`` is validated into one typed :class:`PackEditCommand` (AD-13). The editor's
structured change (:class:`~delivery_contracts.pack_editor.PackEditOutput`) is applied by
:func:`apply_pack_edit`: it may only replace the text of existing client-text blocks
(:func:`editable_blocks`: slide text, table cells, Claims, notes, an empty owner, the cover
message), a Claim's Citations, and an ID that names nothing of the run (to a valid one). An
unknown location, or an edit that changes nothing,
refuses the whole edit. The changed blocks are checked in
:mod:`~delivery_copilot.domain.pack_edit_warnings`. :func:`edit_log_summary` keeps the
editor's summary for the edit log only when it cannot be quoting the pack.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from typing import Final

from pydantic import ValidationError

from delivery_contracts.base import ContractModel, Text
from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.pack_editor import PackEditOutput
from delivery_contracts.program_config import SimpleName
from delivery_contracts.signals import Citation
from delivery_contracts.steerco_pack import SteercoPack
from delivery_copilot.domain.cover_message import PLACEHOLDER_BULLETS, cover_message_blocks
from delivery_copilot.domain.errors import InvalidRequestError, PackEditRejectedError
from delivery_copilot.domain.number_checks import (
    FACT_TOKEN,
    ProseText,
)
from delivery_copilot.domain.pack_checks import (
    pack_claims,
    pack_text_blocks,
)
from delivery_copilot.domain.pack_draft import SlideNotes
from delivery_copilot.domain.pack_text_checks import UnknownId
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.steerco_deck_values import (
    OWNER_PLACEHOLDER,
    pack_citation_label,
)

NOTES_PREFIX: Final = "notes."
COVER_PREFIX: Final = "cover_message."
NO_CITATION: Final = "no Citation"
MAX_SUMMARY_WORDS: Final = 12
QUOTE_WORDS: Final = 4
MIN_SHORT_BLOCK_WORDS: Final = 2
"""A whole block of 2 or 3 words (an owner, a short title) repeated in a summary quotes it."""
"""A summary sharing this many consecutive words with the pack may be quoting it."""
CODE_SUMMARY: Final = "edited {locations}"
_PATH_PART: Final = re.compile(r"([a-z_]+)|\[(\d+)\]")
_WORD: Final = re.compile(r"\w+")
_QUOTE_MARKS: Final = frozenset("\"'`\u201c\u201d\u2018\u2019\u201e\u00ab\u00bb")
"""Straight, curly and angle quote marks: a summary holding one may be quoting the pack."""


class PackEditCommand(ContractModel):
    """The DM's edit request on one run's pack.

    Attributes:
        run_id: The run whose pack is edited.
        request: The DM's request in their own words.
    """

    run_id: SimpleName
    request: Text


def parse_pack_edit_command(raw: Mapping[str, object]) -> PackEditCommand:
    """Validate ``raw`` into one typed :class:`PackEditCommand`.

    Raises:
        InvalidRequestError: If the request is missing or blank, or the run ID is not a
            simple name; the message names the field, never the value given.
    """
    request = raw.get("request")
    if not isinstance(request, str) or not request.strip():
        msg = "an edit needs a request: say what to change, in quotes; nothing was written"
        raise InvalidRequestError(msg)
    try:
        return PackEditCommand.model_validate(dict(raw))
    except ValidationError as error:
        fields = ", ".join(
            ".".join(str(part) for part in issue["loc"]) or "command"
            for issue in error.errors(include_url=False, include_input=False)
        )
        msg = f"invalid edit command: {fields}; nothing was written"
        raise InvalidRequestError(msg) from error


# --- applying ---


def _empty_owners(pack: SteercoPack) -> Iterator[ProseText]:
    rows = (
        *((f"decisions[{i}]", decision.owner) for i, decision in enumerate(pack.decisions)),
        *((f"risks.rows[{i}]", risk.owner) for i, risk in enumerate(pack.risks.rows)),
        *((f"previous_actions[{i}]", a.owner) for i, a in enumerate(pack.previous_actions)),
    )
    for row, owner in rows:
        if owner is None:
            yield ProseText(f"{row}.owner", OWNER_PLACEHOLDER)


def editable_blocks(
    version: PackVersion, unknown: Iterable[UnknownId] = ()
) -> tuple[ProseText, ...]:
    """Return every text the DM can edit: pack, notes, empty owners, cover message.

    Each ``unknown`` ID that can be changed to a valid one is a block too.

    An empty owner is the ``[Owner]`` placeholder; a cover message that was never drafted is
    its placeholder bullets.
    """
    return (
        *pack_text_blocks(version.pack, version.slide_notes),
        *_empty_owners(version.pack),
        *cover_message_blocks(version.cover_message or PLACEHOLDER_BULLETS),
        *(ProseText(entry.location, entry.identifier) for entry in unknown if entry.valid),
    )


@dataclass(frozen=True)
class ChangedText:
    """One block the edit changed: where, the text before and the text after.

    ``citations`` holds a Claim's Citations before and after, when the edit changed them.
    """

    location: str
    old: str
    new: str
    citations: tuple[str, str] | None = None


@dataclass(frozen=True)
class AppliedChanges:
    """The next version and the blocks it changed, in the order the editor gave them."""

    version: PackVersion
    changes: tuple[ChangedText, ...]

    @property
    def locations(self) -> tuple[str, ...]:
        """The changed locations, in order."""
        return tuple(change.location for change in self.changes)


def _path(location: str) -> list[str | int]:
    return [name if name else int(index) for name, index in _PATH_PART.findall(location)]


def _set(data: object, path: list[str | int], value: object) -> None:
    """Replace what is at ``path`` in the JSON form of the pack."""
    *parents, last = path
    for part in parents:
        data = data[part]  # type: ignore[index]  # a known location's path exists
    data[last] = value  # type: ignore[index]  # a known location's path exists


def _replaced_pack(
    pack: SteercoPack, changes: Mapping[str, str], cited: Mapping[str, tuple[Citation, ...]]
) -> SteercoPack:
    data = pack.model_dump(mode="json")
    for location, text in changes.items():
        _set(data, _path(location), text)
    for location, citations in cited.items():
        dumped = [citation.model_dump(mode="json") for citation in citations]
        _set(data, [*_path(location)[:-1], "citations"], dumped)
    try:
        return SteercoPack.model_validate(data)
    except ValidationError as error:  # e.g. one RAG subject listed twice
        msg = "the edit leaves an invalid pack; nothing was written"
        raise PackEditRejectedError(msg) from error


def _replaced_cover(
    cover: CoverMessageOutput | None, changes: Mapping[str, str]
) -> CoverMessageOutput | None:
    """The cover message with its changed bullets; None when the edit changes none."""
    if not changes:
        return None
    bullets = (cover or PLACEHOLDER_BULLETS).model_dump()
    bullets.update({where.removeprefix(COVER_PREFIX): text for where, text in changes.items()})
    return CoverMessageOutput.model_validate(bullets)


def _replaced_notes(
    notes: tuple[SlideNotes, ...], changes: Mapping[str, str]
) -> tuple[SlideNotes, ...]:
    return tuple(
        SlideNotes(
            slide.slide,
            tuple(
                changes.get(f"{slide.location}[{index}]", sentence)
                for index, sentence in enumerate(slide.sentences)
            ),
            slide.decision,
        )
        for slide in notes
    )


def _label(citations: Iterable[Citation]) -> str:
    cited = tuple(citations)
    return pack_citation_label(cited) if cited else NO_CITATION


def _new_citations(
    output: PackEditOutput, pack: SteercoPack
) -> dict[str, tuple[tuple[Citation, ...], tuple[str, str]]]:
    """Each Claim location with changed Citations: the new ones, and both labels.

    Raises:
        PackEditRejectedError: If Citations are given for a block that is not a Claim.
    """
    claims = dict(pack_claims(pack))
    changed: dict[str, tuple[tuple[Citation, ...], tuple[str, str]]] = {}
    for change in output.changes:
        if change.citations is None:
            continue
        claim = claims.get(change.location)
        if claim is None:
            msg = f"only a Claim has Citations, not {change.location}; nothing was written"
            raise PackEditRejectedError(msg)
        if change.citations != claim.citations:
            labels = (_label(claim.citations), _label(change.citations))
            changed[change.location] = (change.citations, labels)
    return changed


def _split(changes: Iterable[ChangedText]) -> tuple[dict[str, str], dict[str, str], dict[str, str]]:
    """The new texts by location: the pack's, the notes' and the cover message's."""
    pack: dict[str, str] = {}
    notes: dict[str, str] = {}
    cover: dict[str, str] = {}
    for change in changes:
        in_notes = change.location.startswith(NOTES_PREFIX)
        part = notes if in_notes else cover if change.location.startswith(COVER_PREFIX) else pack
        part[change.location] = change.new
    return pack, notes, cover


def _check_ids(output: PackEditOutput, unknown: Iterable[UnknownId]) -> None:
    valid = {entry.location: entry.valid for entry in unknown}
    for change in output.changes:
        ids = valid.get(change.location)
        if ids is not None and change.new_text not in ids:
            msg = f"{change.location} can only be one of {', '.join(ids)}; nothing was written"
            raise PackEditRejectedError(msg)


def apply_pack_edit(
    current: PackVersion, output: PackEditOutput, unknown: tuple[UnknownId, ...] = ()
) -> AppliedChanges:
    """Apply the editor's replacements to ``current`` and return the next version.

    ``unknown`` holds the version's IDs that name nothing of the run: editable, to a valid one.

    A replacement equal to the current text, with no new Citations, is left out.

    Raises:
        PackEditRejectedError: If a location is not an editable block of the pack, Citations
            are given for a block that is not a Claim, an ID is not a valid one, or nothing
            changes; nothing is applied.
    """
    texts = {block.location: block.text for block in editable_blocks(current, unknown)}
    nowhere = [change.location for change in output.changes if change.location not in texts]
    if nowhere:
        msg = (
            f"the edit names no client text at {', '.join(nowhere)}: only the text of existing "
            "slide text, table cells, Claims, notes, owners and the cover message can change; "
            "nothing was written"
        )
        raise PackEditRejectedError(msg)
    _check_ids(output, unknown)
    cited = _new_citations(output, current.pack)
    changes = tuple(
        ChangedText(
            change.location,
            texts[change.location],
            change.new_text,
            cited[change.location][1] if change.location in cited else None,
        )
        for change in output.changes
        if change.new_text != texts[change.location] or change.location in cited
    )
    if not changes:
        msg = "the edit changes nothing: every replacement equals the current text"
        raise PackEditRejectedError(msg)
    in_pack, in_notes, in_cover = _split(changes)
    citations = {location: new for location, (new, _) in cited.items()}
    version = current.next_version(
        _replaced_pack(current.pack, in_pack, citations),
        _replaced_notes(current.slide_notes, in_notes),
        _replaced_cover(current.cover_message, in_cover),
    )
    return AppliedChanges(version, changes)


# --- the log's summary ---


def _grams(words: list[str], size: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _pack_phrases(version: PackVersion) -> set[tuple[str, ...]]:
    """Every 4 consecutive words of a block, and the whole of each 2- or 3-word block."""
    phrases: set[tuple[str, ...]] = set()
    for block in editable_blocks(version):
        words = _words(block.text)
        if MIN_SHORT_BLOCK_WORDS <= len(words) < QUOTE_WORDS:
            phrases.add(tuple(words))
        phrases |= _grams(words, QUOTE_WORDS)
    return phrases


def _may_quote(summary: str, before: PackVersion, applied: AppliedChanges) -> bool:
    if any(char.isdigit() or char in _QUOTE_MARKS for char in summary):
        return True
    if FACT_TOKEN.search(summary) or "[[" in summary:
        return True
    words = _words(summary)
    grams = set().union(
        *(_grams(words, size) for size in range(MIN_SHORT_BLOCK_WORDS, QUOTE_WORDS + 1))
    )
    return bool(grams & (_pack_phrases(before) | _pack_phrases(applied.version)))


def edit_log_summary(summary: str, before: PackVersion, applied: AppliedChanges) -> str:
    """Return the edit log's summary of the edit: never text of the pack.

    The editor's summary is collapsed to at most 12 words. If it holds a digit, a fact
    token, a quote mark, any 4 consecutive words of the pack's text before or after the edit,
    or the whole of a 2- or 3-word block as consecutive words, ``edited <locations>`` is
    returned instead.
    """
    if _may_quote(summary, before, applied):
        return CODE_SUMMARY.format(locations=", ".join(applied.locations))
    return " ".join(summary.split()[:MAX_SUMMARY_WORDS])
