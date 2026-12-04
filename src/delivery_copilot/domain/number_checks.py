"""Checks that an analyst wrote no number of its own and cited only known facts (G-8, AD-5).

An analyst refers to every quantity as a fact token ``[[fact:<fact ID>]]``; the page puts the
fact's value in its place (:func:`split_fact_tokens`). Its prose is collected by
:func:`analyst_prose` from any :class:`AnalystOutput`, so every analyst reuses the two checks:

- :func:`no_literal_numbers`: after fact tokens and the record IDs of the run (``known_ids``,
  from :func:`record_ids`; a token only shaped like one, such as ``EUR-1200``, stays) are
  removed, no digit may remain. Text inside double quotes (verbatim quotes, found by
  :func:`quoted_spans` and checked word for word by the verification gate) and the RAID
  rating anchor IDs ``L1``-``L5`` and ``I1``-``I5`` are also removed unless the caller turns
  that off (``allow_quotes``, ``allow_anchor_ids``); the Finance Analyst turns both off.
- :func:`fact_ids_known`: every fact token is well formed, and every token and
  ``FactCitation`` names a fact in the run's Fact Registry.

Both return a :class:`CheckResult` whose detail is written by code: locations and the
unknown fact IDs of a known namespace only, never the offending text.

Limit: the check sees only decimal digits. Number words ("forty") and other numerals ("½",
"²") pass it; the prompts forbid them, and the support verifier (Story 3.10) reads only
the Claims :func:`~delivery_copilot.domain.claim_support.support_pair` selects, so it is no
full backstop.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterable, Iterator
from dataclasses import dataclass
from typing import Final

from pydantic import BaseModel

from delivery_contracts.analyst_output import AnalystOutput, Statement, SuspectedInjection
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import FACT_NAMESPACES, FactRegistry
from delivery_contracts.signals import FactCitation, Signal
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.runs import WeekSnapshot

NO_LITERAL_NUMBERS: Final = "no_literal_numbers"
FACT_IDS_KNOWN: Final = "fact_ids_known"

FACT_TOKEN: Final = re.compile(r"\[\[fact:([^\]]*)\]\]")
"""A fact token; its group is the fact ID as written (possibly malformed)."""
_FACT_ID: Final = re.compile(r"[a-z][a-z0-9_]*(?:\.[a-z][a-z0-9_]*)+")
"""A well-formed fact ID, as the ``FactId`` contract pattern."""
_QUOTED: Final = re.compile(
    '"[^"]*"|\N{LEFT DOUBLE QUOTATION MARK}[^\N{RIGHT DOUBLE QUOTATION MARK}]*'
    "\N{RIGHT DOUBLE QUOTATION MARK}"
)
"""A verbatim quote in straight or curly double quotes; checked word for word elsewhere."""
RECORD_ID: Final = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")
"""Shaped like a record ID: capital letter first, at least one hyphen (``MS-03``)."""
_ID_FIELD_SUFFIX: Final = "_id"
_ANCHOR_ID: Final = re.compile(r"\b[LI][1-5]\b")
"""A written likelihood or impact anchor of the RAID rubric."""
_DIGIT: Final = re.compile(r"\d")


@dataclass(frozen=True)
class ProseText:
    """One piece of agent prose and where it is in the output.

    Attributes:
        location: Path of the text in the output, e.g. ``explanations[0].statement``.
        text: The text as the agent wrote it.
        cited_fact_ids: Fact IDs of the ``FactCitation``s of its statement, if any.
    """

    location: str
    text: str
    cited_fact_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class FactRef:
    """A fact token in prose: the page shows the fact's value here."""

    fact_id: str


def quoted_spans(text: str) -> tuple[str, ...]:
    """Return the text inside each straight or curly double-quoted span of ``text``, in order."""
    return tuple(match.group(0)[1:-1] for match in _QUOTED.finditer(text))


def without_quotes(text: str) -> str:
    """Return ``text`` with each double-quoted span, quotes included, replaced by a space."""
    return _QUOTED.sub(" ", text)


def split_fact_tokens(text: str) -> tuple[str | FactRef, ...]:
    """Split ``text`` into plain text and fact references, in order; empty text is dropped."""
    parts: list[str | FactRef] = []
    position = 0
    for match in FACT_TOKEN.finditer(text):
        if match.start() > position:
            parts.append(text[position : match.start()])
        parts.append(FactRef(match.group(1)))
        position = match.end()
    if position < len(text):
        parts.append(text[position:])
    return tuple(parts)


def _walk(value: object, path: str) -> Iterator[ProseText]:
    if isinstance(value, Statement):
        cited = tuple(c.fact_id for c in value.citations if isinstance(c, FactCitation))
        yield ProseText(path, value.text, cited)
    elif isinstance(value, SuspectedInjection):
        yield ProseText(f"{path}.reason", value.reason)
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _walk(getattr(value, name), f"{path}.{name}" if path else name)
    elif isinstance(value, tuple):
        for index, item in enumerate(value):
            yield from _walk(item, f"{path}[{index}]")


def analyst_prose(output: AnalystOutput) -> tuple[ProseText, ...]:
    """Return every Statement text and suspected-injection reason of ``output``, in order."""
    return tuple(_walk(output, ""))


def _ids_of(value: object, found: set[str]) -> None:
    if isinstance(value, BaseModel):
        for name in type(value).model_fields:
            item = getattr(value, name)
            if name.endswith(_ID_FIELD_SUFFIX) and isinstance(item, str):
                found.add(item)
            else:
                _ids_of(item, found)
    elif isinstance(value, tuple):
        for item in value:
            _ids_of(item, found)


def record_ids(snapshot: WeekSnapshot, signals: Iterable[Signal]) -> frozenset[str]:
    """Return every record ID of the loaded week and the run's Signal IDs.

    A record ID is any ``*_id`` value of a valid record, nested records included (e.g. each
    utterance of a Transcript).
    """
    found: set[str] = set()
    for result in snapshot.datasets.values():
        for record in result.valid:
            _ids_of(record, found)
    found.update(signal.signal_id for signal in signals)
    return frozenset(found)


def _without_allowed(
    text: str, known_ids: Collection[str], *, allow_quotes: bool, allow_anchor_ids: bool
) -> str:
    text = FACT_TOKEN.sub(" ", text)
    if allow_quotes:
        text = _QUOTED.sub(" ", text)
    text = RECORD_ID.sub(lambda m: " " if m.group(0) in known_ids else m.group(0), text)
    if allow_anchor_ids:
        text = _ANCHOR_ID.sub(" ", text)
    return text


def no_literal_numbers(
    texts: Iterable[ProseText],
    *,
    known_ids: Collection[str],
    allow_quotes: bool = True,
    allow_anchor_ids: bool = True,
) -> CheckResult:
    """Check that no prose holds a number the agent wrote itself.

    Args:
        texts: The agent's prose.
        known_ids: Record and Signal IDs of the run (:func:`record_ids`); only these are
            allowed digits as record IDs.
        allow_quotes: Whether text inside double quotes is exempt (verbatim quotes).
        allow_anchor_ids: Whether the RAID anchor IDs ``L1``-``L5``, ``I1``-``I5`` are exempt.

    Fails with ``number_mismatch``, naming each location that holds a digit outside a fact
    token, a known record ID and, where allowed, a quote or an anchor ID.
    """
    failing = [
        t.location
        for t in texts
        if _DIGIT.search(
            _without_allowed(
                t.text, known_ids, allow_quotes=allow_quotes, allow_anchor_ids=allow_anchor_ids
            )
        )
    ]
    if not failing:
        return CheckResult.ok(NO_LITERAL_NUMBERS)
    detail = f"literal numbers written by the agent in: {', '.join(dict.fromkeys(failing))}"
    return CheckResult.failed(NO_LITERAL_NUMBERS, ErrorType.NUMBER_MISMATCH, detail)


def fact_ids_known(texts: Iterable[ProseText], registry: FactRegistry) -> CheckResult:
    """Check that every fact token is well formed and every cited fact is registered.

    Fails with ``wrong_citation``, naming each unknown fact ID of a known namespace with its
    locations, counting the unknown IDs of no known namespace with their locations, and naming
    each location holding a malformed token. Text that is not a known namespace's ID could
    be anything (a name, say), so it is never echoed.
    """
    unknown: dict[str, list[str]] = {}
    malformed: list[str] = []
    for text in texts:
        written = FACT_TOKEN.findall(text.text)
        if any(not _FACT_ID.fullmatch(identifier) for identifier in written):
            malformed.append(text.location)
        well_formed = [identifier for identifier in written if _FACT_ID.fullmatch(identifier)]
        for identifier in dict.fromkeys((*well_formed, *text.cited_fact_ids)):
            if identifier not in registry:
                unknown.setdefault(identifier, []).append(text.location)
    if not unknown and not malformed:
        return CheckResult.ok(FACT_IDS_KNOWN)
    problems: list[str] = []
    named = {i: where for i, where in unknown.items() if i.split(".", 1)[0] in FACT_NAMESPACES}
    if named:
        listed = ", ".join(f"{fid} (in {', '.join(where)})" for fid, where in named.items())
        problems.append(f"fact IDs not in the run's Fact Registry: {listed}")
    others = {i: where for i, where in unknown.items() if i not in named}
    if others:
        places = dict.fromkeys(place for where in others.values() for place in where)
        problems.append(f"{len(others)} fact IDs of no fact namespace in: {', '.join(places)}")
    if malformed:
        problems.append(f"malformed fact tokens in: {', '.join(dict.fromkeys(malformed))}")
    return CheckResult.failed(FACT_IDS_KNOWN, ErrorType.WRONG_CITATION, "; ".join(problems))
