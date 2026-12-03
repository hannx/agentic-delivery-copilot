"""A conversational edit of the SteerCo Pack, applied and checked by code (FR-23, FR-26, FR-42).

``copilot edit`` is validated into one typed :class:`PackEditCommand` (AD-13). The editor's
structured change (:class:`~delivery_contracts.pack_editor.PackEditOutput`) is applied by
:func:`apply_pack_edit`: it may only replace the text of existing client-text blocks
(:func:`~delivery_copilot.domain.pack_checks.pack_text_blocks`: slide text, table cells,
Claims, notes); an unknown location, or an edit whose every replacement equals the current
text, refuses the whole edit. :func:`edit_warnings` checks the changed blocks only and turns
what fails into warnings the DM sees (the version is still written): internal financials,
a number not from source, an uncited Claim, a gained placeholder. :func:`edit_log_summary`
keeps the editor's summary for the edit log only when it cannot be quoting the pack.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Final

from pydantic import BaseModel, ValidationError

from delivery_contracts.base import ContractModel, Text
from delivery_contracts.facts import FactRegistry
from delivery_contracts.pack_editor import PackEditOutput
from delivery_contracts.program_config import SimpleName
from delivery_contracts.signals import FactCitation
from delivery_contracts.steerco_pack import PackClaim, SteercoPack
from delivery_copilot.domain.client_safe import CLIENT_SAFE
from delivery_copilot.domain.errors import InvalidRequestError, PackEditRejectedError
from delivery_copilot.domain.number_checks import FACT_TOKEN, FactRef, split_fact_tokens
from delivery_copilot.domain.pack_checks import TextFailure, check_client_text, pack_text_blocks
from delivery_copilot.domain.pack_draft import SlideNotes
from delivery_copilot.domain.pack_versions import EditWarningKind, PackVersion
from delivery_copilot.domain.steerco_deck_values import BRACKETED

NOTES_PREFIX: Final = "notes."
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


@dataclass(frozen=True)
class ChangedText:
    """One block the edit changed: where, the text before and the text after."""

    location: str
    old: str
    new: str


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


def _set_text(data: object, path: list[str | int], text: str) -> None:
    """Replace the string at ``path`` in the JSON form of the pack."""
    *parents, last = path
    for part in parents:
        data = data[part]  # type: ignore[index]  # a known location's path exists
    data[last] = text  # type: ignore[index]  # a known location's path exists


def _replaced_pack(pack: SteercoPack, changes: Mapping[str, str]) -> SteercoPack:
    data = pack.model_dump(mode="json")
    for location, text in changes.items():
        _set_text(data, _path(location), text)
    return SteercoPack.model_validate(data)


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


def apply_pack_edit(current: PackVersion, output: PackEditOutput) -> AppliedChanges:
    """Apply the editor's replacements to ``current`` and return the next version.

    A replacement equal to the current text is not a change and is left out.

    Raises:
        PackEditRejectedError: If a location is not a client-text block of the pack, or no
            replacement changes anything; nothing is applied.
    """
    texts = {b.location: b.text for b in pack_text_blocks(current.pack, current.slide_notes)}
    unknown = [change.location for change in output.changes if change.location not in texts]
    if unknown:
        msg = (
            f"the edit names no client text at {', '.join(unknown)}: only the text of existing "
            "slide text, table cells, Claims and notes can change; nothing was written"
        )
        raise PackEditRejectedError(msg)
    changes = tuple(
        ChangedText(change.location, texts[change.location], change.new_text)
        for change in output.changes
        if change.new_text != texts[change.location]
    )
    if not changes:
        msg = "the edit changes nothing: every replacement equals the current text"
        raise PackEditRejectedError(msg)
    in_notes = {c.location: c.new for c in changes if c.location.startswith(NOTES_PREFIX)}
    in_pack = {c.location: c.new for c in changes if c.location not in in_notes}
    version = current.next_version(
        _replaced_pack(current.pack, in_pack), _replaced_notes(current.slide_notes, in_notes)
    )
    return AppliedChanges(version, changes)


# --- warnings ---


@dataclass(frozen=True)
class EditWarning:
    """A warning on one changed block, shown to the DM; the version is still written.

    Attributes:
        kind: What is wrong.
        location: The changed block.
        detail: Code-written reason.
    """

    kind: EditWarningKind
    location: str
    detail: str


@dataclass(frozen=True)
class EditCheck:
    """The warnings of an edit and the failed client-text checks behind them.

    Attributes:
        warnings: One per kind and changed block, in block order.
        failures: Every failed check of a changed block; each writes one Error Log entry.
    """

    warnings: tuple[EditWarning, ...]
    failures: tuple[TextFailure, ...]

    @property
    def kinds(self) -> tuple[EditWarningKind, ...]:
        """The warning kinds, each once, in order."""
        return tuple(dict.fromkeys(warning.kind for warning in self.warnings))


def _join(path: str, name: str) -> str:
    return f"{path}.{name}" if path else name


def _claims(value: object, path: str) -> Iterator[tuple[str, PackClaim]]:
    """Every Claim of the pack with the location of its text."""
    if isinstance(value, PackClaim):
        yield _join(path, "text"), value
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _claims(getattr(value, name), _join(path, name))
    elif isinstance(value, tuple):
        for index, item in enumerate(value):
            yield from _claims(item, f"{path}[{index}]")


def _uncited(claim: PackClaim, text: str) -> str | None:
    """Why a changed Claim is uncited, or None when it is cited."""
    if not claim.citations:
        return "the Claim cites no source"
    cited = {c.fact_id for c in claim.citations if isinstance(c, FactCitation)}
    missing = [fid for fid in dict.fromkeys(FACT_TOKEN.findall(text)) if fid not in cited]
    if missing:
        return f"the Claim does not cite fact {', '.join(missing)}"
    return None


def _placeholders(text: str) -> Counter[str]:
    return Counter(
        match.group(0)
        for part in split_fact_tokens(text)
        if not isinstance(part, FactRef)
        for match in BRACKETED.finditer(part)
    )


def _check_warning(failure: TextFailure) -> EditWarning:
    kind = (
        EditWarningKind.INTERNAL_FINANCIALS
        if failure.result.check == CLIENT_SAFE
        else EditWarningKind.NUMBER_NOT_FROM_SOURCE
    )
    detail = failure.result.detail.removeprefix(f"{failure.location}: ")
    return EditWarning(kind, failure.location, detail)


def _block_warnings(
    change: ChangedText, failures: tuple[TextFailure, ...], claim: PackClaim | None
) -> Iterator[EditWarning]:
    seen: set[EditWarningKind] = set()
    for failure in failures:
        warning = _check_warning(failure)
        if warning.kind not in seen:
            seen.add(warning.kind)
            yield warning
    reason = None if claim is None else _uncited(claim, change.new)
    if reason is not None:
        yield EditWarning(EditWarningKind.UNCITED_CLAIM, change.location, reason)
    gained = _placeholders(change.new) - _placeholders(change.old)
    if gained:
        detail = f"gains placeholder {', '.join(gained)}"
        yield EditWarning(EditWarningKind.PLACEHOLDER, change.location, detail)


def edit_warnings(applied: AppliedChanges, registry: FactRegistry) -> EditCheck:
    """Check the changed blocks of ``applied`` and return their warnings and failures.

    Each changed block gets the client-safe, number and fact-ID checks (5.5's
    :func:`check_client_text`); a failed client-safe check warns internal financials, a
    failed number or fact-ID check warns number not from source. A changed Claim without
    Citations, or with a fact token it does not cite, warns uncited Claim; a changed block
    with a bracketed placeholder its old text did not have warns placeholder.

    Args:
        applied: The edit as applied; it holds each changed block's old text.
        registry: The run's Fact Registry, internal facts included.
    """
    version = applied.version
    blocks = {b.location: b for b in pack_text_blocks(version.pack, version.slide_notes)}
    claims = dict(_claims(version.pack, ""))
    warnings: list[EditWarning] = []
    failures: list[TextFailure] = []
    for change in applied.changes:
        found = check_client_text((blocks[change.location],), registry)
        failures.extend(found)
        warnings.extend(_block_warnings(change, found, claims.get(change.location)))
    return EditCheck(tuple(warnings), tuple(failures))


# --- the log's summary ---


def _grams(words: list[str], size: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + size]) for i in range(len(words) - size + 1)}


def _words(text: str) -> list[str]:
    return _WORD.findall(text.lower())


def _pack_phrases(version: PackVersion) -> set[tuple[str, ...]]:
    """Every 4 consecutive words of a block, and the whole of each 2- or 3-word block."""
    phrases: set[tuple[str, ...]] = set()
    for block in pack_text_blocks(version.pack, version.slide_notes):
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
