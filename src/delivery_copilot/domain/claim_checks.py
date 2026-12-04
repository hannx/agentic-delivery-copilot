"""The verification gate's code checks of one Claim (Story 3.9, AD-7, G-1, G-8).

Every check is a pure function returning a :class:`CheckResult`; :func:`check_claim` runs all
of them on one Claim, in a fixed order:

- :func:`citations_exist`: every Work Item and utterance Citation names a record of the run
  (``wrong_citation``). Fact Citations are checked by ``fact_ids_known``.
- :func:`speaker_ids_match`: an utterance Citation's Speaker ID is the utterance's
  (``wrong_speaker``): the Tax API misattribution.
- :func:`quotes_match`: every double-quoted span is word for word (case and apostrophe style
  ignored) in a cited utterance or in a cited Work Item's title or description, compared
  without the untrusted-data markers. When it is word for word in another utterance of the
  week by a speaker the Claim did not cite, it fails with ``wrong_speaker``, else with
  ``wrong_citation``.
- ``no_literal_numbers`` and ``fact_ids_known`` (:mod:`number_checks`), with the step's
  :class:`ClaimRules` (the Finance Analyst keeps quotes and anchor IDs off).
- ``no_person_named`` and ``no_person_evaluated`` (:mod:`people_checks`).

Details are code-written: record IDs and Speaker IDs, never the Claim's or the source's
text; a cited ID that is not shaped like a record ID is not echoed.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Final

from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import FactRegistry
from delivery_contracts.finance import ApprovedChangeRequest
from delivery_contracts.signals import FactCitation, Signal, UtteranceCitation, WorkItemCitation
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import Claim
from delivery_copilot.domain.number_checks import (
    ProseText,
    fact_ids_known,
    no_literal_numbers,
    quoted_spans,
    record_ids,
)
from delivery_copilot.domain.people_checks import no_person_evaluated, no_person_named
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import unmark

CITATIONS_EXIST: Final = "citations_exist"
SPEAKER_IDS_MATCH: Final = "speaker_ids_match"
QUOTES_MATCH: Final = "quotes_match"
CLAIM_PROSE_LOCATION: Final = "this Claim"
"""Where the number checks say the Claim's prose is: equal Claims give equal details."""

_APOSTROPHES: Final = str.maketrans(
    dict.fromkeys(
        "\N{LEFT SINGLE QUOTATION MARK}\N{RIGHT SINGLE QUOTATION MARK}"
        "\N{MODIFIER LETTER APOSTROPHE}\N{ACUTE ACCENT}\N{GRAVE ACCENT}",
        "'",
    )
)
"""Every apostrophe style, made straight before words are compared."""
_WORD: Final = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
_ID_SHAPE: Final = re.compile(r"^[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+$")
"""Shaped like a record ID (``INT-999``); only such an unknown ID is named in a detail."""
_UNSHAPED: Final = "an ID not shaped like a record ID"


def claim_words(text: str) -> tuple[str, ...]:
    """The words of ``text``, lower case, with every apostrophe style made straight."""
    return tuple(_WORD.findall(text.translate(_APOSTROPHES).casefold()))


def holds_words(source: tuple[str, ...], quote: tuple[str, ...]) -> bool:
    """Whether ``source`` holds ``quote`` word for word."""
    size = len(quote)
    return any(source[start : start + size] == quote for start in range(len(source) - size + 1))


@dataclass(frozen=True)
class SpokenText:
    """One utterance of the week: who said it and its words, unmarked."""

    speaker_id: str
    words: tuple[str, ...]


@dataclass(frozen=True)
class ClaimRecords:
    """What the checks compare a Claim with: the run's records and facts.

    Attributes:
        utterances: Every utterance of the week by utterance ID, in Transcript order.
        work_items: The words of each Work Item's title and description, unmarked.
        known_ids: Record and Signal IDs of the run (``record_ids``).
        registry: The run's Fact Registry.
        change_request_ids: The IDs of the Program's approved Change Requests.
    """

    utterances: Mapping[str, SpokenText] = field(default_factory=dict)
    work_items: Mapping[str, tuple[tuple[str, ...], ...]] = field(default_factory=dict)
    known_ids: frozenset[str] = frozenset()
    registry: FactRegistry = field(default_factory=FactRegistry)
    change_request_ids: frozenset[str] = frozenset()

    @classmethod
    def from_snapshot(
        cls, snapshot: WeekSnapshot, signals: Iterable[Signal], registry: FactRegistry
    ) -> ClaimRecords:
        """Return the records of ``snapshot``, the IDs of ``signals`` and ``registry``."""
        utterances: dict[str, SpokenText] = {}
        work_items: dict[str, tuple[tuple[str, ...], ...]] = {}
        for name in ("transcripts", "work_items"):
            result = snapshot.datasets.get(name)
            for record in () if result is None else result.valid:
                if isinstance(record, Transcript):
                    for said in record.utterances:
                        utterances[said.utterance_id] = SpokenText(
                            said.speaker_id, claim_words(unmark(said.text))
                        )
                elif isinstance(record, WorkItem):
                    texts = (record.title, record.description)
                    work_items[record.work_item_id] = tuple(
                        claim_words(unmark(text)) for text in texts if text is not None
                    )
        return cls(
            utterances=utterances,
            work_items=work_items,
            known_ids=record_ids(snapshot, signals),
            registry=registry,
            change_request_ids=_change_request_ids(snapshot),
        )


def _change_request_ids(snapshot: WeekSnapshot) -> frozenset[str]:
    result = snapshot.datasets.get("change_requests")
    records = () if result is None else result.valid
    return frozenset(r.change_request_id for r in records if isinstance(r, ApprovedChangeRequest))


@dataclass(frozen=True)
class ClaimRules:
    """A step's options for the number check of its Claims.

    Attributes:
        allow_quotes: Whether digits inside double quotes are allowed (verbatim quotes).
        allow_anchor_ids: Whether the RAID anchor IDs ``L1``-``L5``, ``I1``-``I5`` are.
    """

    allow_quotes: bool = True
    allow_anchor_ids: bool = True


def shown_id(identifier: str) -> str:
    """Return ``identifier`` if it is shaped like a record ID; other text is never echoed."""
    return identifier if _ID_SHAPE.fullmatch(identifier) else _UNSHAPED


def citations_exist(claim: Claim, records: ClaimRecords) -> CheckResult:
    """Check that every Work Item and utterance Citation names a record of the run."""
    unknown: list[tuple[str, str]] = []
    for citation in claim.citations:
        if isinstance(citation, WorkItemCitation):
            known, kind, identifier = records.work_items.keys(), "Work Item", citation.work_item_id
        elif isinstance(citation, UtteranceCitation):
            known, kind, identifier = records.utterances.keys(), "utterance", citation.utterance_id
        else:
            continue
        if identifier not in known:
            unknown.append((kind, identifier))
    if not unknown:
        return CheckResult.ok(CITATIONS_EXIST)
    named = ", ".join(f"{kind} {shown_id(identifier)}" for kind, identifier in unknown)
    refs = tuple(identifier for _, identifier in unknown if _ID_SHAPE.fullmatch(identifier))
    return CheckResult.failed(
        CITATIONS_EXIST, ErrorType.WRONG_CITATION, f"cites no record of the run: {named}", refs
    )


def speaker_ids_match(claim: Claim, records: ClaimRecords) -> CheckResult:
    """Check that each utterance Citation's Speaker ID is the one who said the utterance."""
    problems: list[str] = []
    refs: list[str] = []
    for citation in claim.citations:
        if not isinstance(citation, UtteranceCitation):
            continue
        said = records.utterances.get(citation.utterance_id)
        if said is None or said.speaker_id == citation.speaker_id:
            continue
        problems.append(
            f"utterance {citation.utterance_id} was said by Speaker ID {said.speaker_id},"
            f" not Speaker ID {shown_id(citation.speaker_id)}"
        )
        refs += [citation.utterance_id, citation.speaker_id, said.speaker_id]
    if not problems:
        return CheckResult.ok(SPEAKER_IDS_MATCH)
    return CheckResult.failed(
        SPEAKER_IDS_MATCH,
        ErrorType.WRONG_SPEAKER,
        "; ".join(problems),
        tuple(r for r in dict.fromkeys(refs) if _ID_SHAPE.fullmatch(r)),
    )


def _cited_words(claim: Claim, records: ClaimRecords) -> list[tuple[str, ...]]:
    texts: list[tuple[str, ...]] = []
    for citation in claim.citations:
        if isinstance(citation, UtteranceCitation):
            said = records.utterances.get(citation.utterance_id)
            if said is not None:
                texts.append(said.words)
        elif isinstance(citation, WorkItemCitation):
            texts += records.work_items.get(citation.work_item_id, ())
    return texts


def _said_elsewhere(
    quote: tuple[str, ...], claim: Claim, records: ClaimRecords
) -> tuple[str, str] | None:
    """The first utterance of the week holding ``quote`` by a speaker the Claim did not cite."""
    cited = {c.speaker_id for c in claim.citations if isinstance(c, UtteranceCitation)}
    for utterance_id, said in records.utterances.items():
        if said.speaker_id not in cited and holds_words(said.words, quote):
            return utterance_id, said.speaker_id
    return None


def quotes_match(claim: Claim, records: ClaimRecords) -> CheckResult:
    """Check that every quote is word for word in a cited utterance or Work Item."""
    sources = _cited_words(claim, records)
    misattributed: list[tuple[str, str]] = []
    unfound = 0
    for span in quoted_spans(claim.text):
        quote = claim_words(span)
        if not quote or any(holds_words(source, quote) for source in sources):
            continue
        elsewhere = _said_elsewhere(quote, claim, records)
        if elsewhere is None:
            unfound += 1
        else:
            misattributed.append(elsewhere)
    if not misattributed and not unfound:
        return CheckResult.ok(QUOTES_MATCH)
    problems = [
        f"a quote was said in utterance {utterance_id} by Speaker ID {speaker_id},"
        " which the Claim does not cite"
        for utterance_id, speaker_id in misattributed
    ]
    if unfound:
        problems.append(
            "1 quote is not word for word in any cited source"
            if unfound == 1
            else f"{unfound} quotes are not word for word in any cited source"
        )
    error_type = ErrorType.WRONG_SPEAKER if misattributed else ErrorType.WRONG_CITATION
    refs = tuple(dict.fromkeys(ref for pair in misattributed for ref in pair))
    return CheckResult.failed(QUOTES_MATCH, error_type, "; ".join(problems), refs)


def check_claim(claim: Claim, records: ClaimRecords, rules: ClaimRules) -> tuple[CheckResult, ...]:
    """Run every code check on ``claim``; returns each check's result, in a fixed order."""
    cited_facts = tuple(c.fact_id for c in claim.citations if isinstance(c, FactCitation))
    prose = (ProseText(CLAIM_PROSE_LOCATION, claim.text, cited_facts),)
    return (
        citations_exist(claim, records),
        speaker_ids_match(claim, records),
        quotes_match(claim, records),
        no_literal_numbers(
            prose,
            known_ids=records.known_ids,
            allow_quotes=rules.allow_quotes,
            allow_anchor_ids=rules.allow_anchor_ids,
        ),
        fact_ids_known(prose, records.registry),
        no_person_named(claim.text),
        no_person_evaluated(claim.text),
    )
