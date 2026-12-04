"""Every text check of the SteerCo Pack and its cover message, per location (FR-20, FR-42, G-5).

:func:`check_pack_text` is run on the Pack writer's draft, on an edit's changed text and at
finalisation. Each text block (slide text, table cells, Claims, presenting notes, cover
message bullets) gets, in this order:

- the client-safe, number and fact-ID checks (:func:`check_client_text`);
- if it is a Claim, the verification gate's Citation, Speaker ID and quote checks;
- the people checks: no person named (an owner field may name one) and none evaluated;
- :func:`no_internal_ids`: no Work Item, Speaker, utterance or Signal ID, nor anything shaped
  like one of the run's;
- :func:`no_transcript_quote`: no quoted words said in a meeting and no :data:`QUOTE_RUN`
  consecutive words of an utterance, unless a Work Item says them too.

Then every ID the pack names must be one of the run's Review Items (an approved Change
Request: one of the Program's). Details are code-written and echo no record's text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Final

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.error_log import ErrorType
from delivery_contracts.steerco_pack import ChangeRequestKind, SteercoPack
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_checks import (
    ClaimRecords,
    citations_exist,
    claim_words,
    holds_words,
    quotes_match,
    shown_id,
    speaker_ids_match,
)
from delivery_copilot.domain.claims import Claim, ClaimIndex, ClaimKey
from delivery_copilot.domain.cover_message import cover_message_blocks
from delivery_copilot.domain.followup import resolve_text
from delivery_copilot.domain.number_checks import ProseText
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_checks import (
    TextFailure,
    check_client_text,
    pack_claims,
    pack_text_blocks,
)
from delivery_copilot.domain.pack_draft import SlideNotes, unknown_subject_ids
from delivery_copilot.domain.pack_writer_inputs import dismissed_ids
from delivery_copilot.domain.people_checks import no_person_evaluated, no_person_named

NO_INTERNAL_IDS: Final = "no_internal_ids"
NO_TRANSCRIPT_QUOTE: Final = "no_transcript_quote"
KNOWN_IDS: Final = "known_ids"
OWNER_SUFFIX: Final = ".owner"
QUOTE_RUN: Final = 6
"""This many consecutive words of an utterance are a quote even without quote marks."""
_SIGNAL_SHAPE: Final = r"SIG\-\d{3}\-\d{3}"
_DIGITS: Final = re.compile(r"\d+")
_DASHES: Final = str.maketrans(
    dict.fromkeys(
        "\N{HYPHEN}\N{NON-BREAKING HYPHEN}\N{FIGURE DASH}\N{EN DASH}\N{EM DASH}\N{MINUS SIGN}", "-"
    )
)
"""Every dash style, made a plain hyphen before IDs are looked for."""
_QUOTE_MARKS: Final = re.compile(
    '"([^"]+)"'
    "|\N{LEFT DOUBLE QUOTATION MARK}([^\N{RIGHT DOUBLE QUOTATION MARK}]+)"
    "|\N{LEFT-POINTING DOUBLE ANGLE QUOTATION MARK}"
    "([^\N{RIGHT-POINTING DOUBLE ANGLE QUOTATION MARK}]+)"
    r"|(?<!\w)['\N{LEFT SINGLE QUOTATION MARK}](.+?)['\N{RIGHT SINGLE QUOTATION MARK}](?!\w)"
)
"""Text in double, angle or single quote marks; an apostrophe inside a word opens nothing."""

type _Phrase = tuple[str, ...]


def _phrases(texts: Iterable[_Phrase]) -> frozenset[_Phrase]:
    return frozenset(
        words[start : start + QUOTE_RUN]
        for words in texts
        for start in range(len(words) - QUOTE_RUN + 1)
    )


@dataclass(frozen=True)
class _Internal:
    """What no client text may hold: the run's internal IDs and what was said in meetings."""

    records: ClaimRecords

    @cached_property
    def ids(self) -> re.Pattern[str]:
        """Matches any ID shaped like the run's Work Item, utterance, Speaker or Signal IDs."""
        speakers = {said.speaker_id for said in self.records.utterances.values()}
        known = {*self.records.work_items, *self.records.utterances, *speakers}
        shapes = {_DIGITS.sub(lambda m: rf"\d{{{len(m.group(0))}}}", re.escape(i)) for i in known}
        return re.compile(
            rf"(?<!\w)(?:{'|'.join(sorted({*shapes, _SIGNAL_SHAPE}))})(?!\w)", re.IGNORECASE
        )

    @cached_property
    def said(self) -> frozenset[_Phrase]:
        """Every :data:`QUOTE_RUN` consecutive words said in a meeting but in no Work Item."""
        spoken = _phrases(said.words for said in self.records.utterances.values())
        written = _phrases(text for texts in self.records.work_items.values() for text in texts)
        return spoken - written


def no_internal_ids(block: ProseText, internal: _Internal) -> CheckResult:
    """Check that client text writes no Work Item, Speaker, utterance or Signal ID."""
    found = tuple(
        dict.fromkeys(m.upper() for m in internal.ids.findall(block.text.translate(_DASHES)))
    )
    if not found:
        return CheckResult.ok(NO_INTERNAL_IDS)
    detail = f"writes internal IDs: {', '.join(found)}"
    return CheckResult.failed(NO_INTERNAL_IDS, ErrorType.WRONG_CITATION, detail, found)


def no_transcript_quote(block: ProseText, internal: _Internal) -> CheckResult:
    """Check that client text, as shown, repeats nothing said in a meeting word for word."""
    text = resolve_text(block.text, internal.records.registry)
    spans = (claim_words(next(filter(None, m.groups()))) for m in _QUOTE_MARKS.finditer(text))
    spoken = tuple(said.words for said in internal.records.utterances.values())
    written = tuple(words for texts in internal.records.work_items.values() for words in texts)
    quoted = any(
        span
        and any(holds_words(said, span) for said in spoken)
        and not any(holds_words(words, span) for words in written)
        for span in spans
    )
    if not quoted and not _phrases((claim_words(text),)) & internal.said:
        return CheckResult.ok(NO_TRANSCRIPT_QUOTE)
    return CheckResult.failed(
        NO_TRANSCRIPT_QUOTE, ErrorType.WRONG_CITATION, "repeats a Transcript word for word"
    )


def _claim_results(claim: Claim, records: ClaimRecords) -> Iterator[CheckResult]:
    yield citations_exist(claim, records)
    yield speaker_ids_match(claim, records)
    yield quotes_match(claim, records)


def _block_failures(
    block: ProseText, claim: Claim | None, internal: _Internal
) -> Iterator[TextFailure]:
    records = internal.records
    yield from check_client_text((block,), records.registry)
    results = [] if claim is None else list(_claim_results(claim, records))
    misquoted = any(not result.passed for result in results[-1:])
    if not block.location.endswith(OWNER_SUFFIX):
        results.append(no_person_named(block.text))
    results += [no_person_evaluated(block.text), no_internal_ids(block, internal)]
    if not misquoted:  # a wrong quote is one problem, not two
        results.append(no_transcript_quote(block, internal))
    for result in results:
        if not result.passed:
            yield located_failure(block.location, result)


def located_failure(location: str, result: CheckResult) -> TextFailure:
    """Return the failure of ``result`` at ``location``, its detail starting with it."""
    return TextFailure(location, replace(result, detail=f"{location}: {result.detail}"))


@dataclass(frozen=True)
class UnknownId:
    """An ID of the pack that names nothing of the run, and the IDs it may be changed to.

    Attributes:
        location: The ID's field.
        identifier: The ID as written.
        what: What it should be, for the failure's detail.
        valid: The run's IDs of that kind; a dismissed one would hide its row, so it is left out.
    """

    location: str
    identifier: str
    what: str
    valid: tuple[str, ...]


def _valid_ids(
    location: str, kind: OverrideKind, pack: SteercoPack, state: EffectiveState
) -> tuple[str, ...]:
    excluded = set(dismissed_ids(state))
    if location.startswith("executive_summary"):  # a subject is listed once
        excluded.update(pack.executive_summary.rag_subject_ids)
    return tuple(
        entry.item.target_id
        for entry in state.items
        if entry.item.kind is kind
        and entry.item.target_id not in excluded
        and (not location.startswith("milestones") or entry.item.label.startswith("Milestone "))
    )


def unknown_ids(
    pack: SteercoPack, state: EffectiveState, records: ClaimRecords
) -> tuple[UnknownId, ...]:
    """Return each ID that is no Review Item or approved Change Request, with the valid ones."""
    subjects = (
        UnknownId(where, i, "a Review Item", _valid_ids(where, kind, pack, state))
        for where, i, kind in unknown_subject_ids(pack, state)
    )
    approved = tuple(sorted(records.change_request_ids))
    return (
        *subjects,
        *(
            UnknownId(
                f"change_requests[{index}].change_request_id",
                row.change_request_id,
                "an approved CR",
                approved,
            )
            for index, row in enumerate(pack.change_requests)
            if row.kind is ChangeRequestKind.APPROVED and row.change_request_id not in approved
        ),
    )


def _id_failures(
    pack: SteercoPack, state: EffectiveState, records: ClaimRecords
) -> Iterator[TextFailure]:
    for unknown in unknown_ids(pack, state, records):
        detail = f"{shown_id(unknown.identifier)} is not {unknown.what} of the run"
        result = CheckResult.failed(KNOWN_IDS, ErrorType.WRONG_CITATION, detail)
        yield located_failure(unknown.location, result)


def check_pack_text(
    pack: SteercoPack,
    notes: Iterable[SlideNotes],
    cover_message: CoverMessageOutput | None,
    state: EffectiveState,
    records: ClaimRecords,
) -> tuple[TextFailure, ...]:
    """Run every text check on each block of the pack, its notes and its cover message.

    Args:
        pack: The structured pack.
        notes: Its presenting notes.
        cover_message: The cover message's bullets; None when not checked.
        state: The run's effective state: its Review Items.
        records: The run's records, facts and IDs.

    Returns:
        One failure per failed check of each block, in block order, then one per unknown ID.
    """
    internal = _Internal(records)
    claims = {where: Claim(where, c.text, c.citations) for where, c in pack_claims(pack)}
    blocks = (
        *pack_text_blocks(pack, notes),
        *(() if cover_message is None else cover_message_blocks(cover_message)),
    )
    failures = [
        failure
        for block in blocks
        for failure in _block_failures(block, claims.get(block.location), internal)
    ]
    return (*failures, *_id_failures(pack, state, records))


def unverified_pack_claims(pack: SteercoPack, failures: Iterable[TextFailure]) -> ClaimIndex:
    """Return the Claims of ``pack`` with a failed check, with why, for the deck to mark."""
    claims = dict(pack_claims(pack))
    reasons: dict[ClaimKey, str] = {}
    for failure in failures:
        claim = claims.get(failure.location)
        if claim is not None:
            reason = f"{failure.result.check}: {failure.result.detail}"
            reasons.setdefault((claim.text, claim.citations), reason)
    return ClaimIndex(reasons)
