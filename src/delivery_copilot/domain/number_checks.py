"""Checks that an analyst wrote no number of its own and cited only known facts (G-8, AD-5).

An analyst refers to every quantity as a fact token ``[[fact:<fact ID>]]``; the page puts the
fact's value in its place (:func:`split_fact_tokens`). Its prose is collected by
:func:`analyst_prose` from any :class:`AnalystOutput`, so every analyst reuses the two checks:

- :func:`no_literal_numbers`: after fact tokens, text inside double quotes (verbatim quotes),
  record IDs (``INT-830``, ``TR-04-1-U08``) and the rating anchor IDs ``L1``-``L5`` and
  ``I1``-``I5`` are removed, no digit may remain.
- :func:`fact_ids_known`: every fact token is well formed, and every token and
  ``FactCitation`` names a fact in the run's Fact Registry.

Both return a :class:`CheckResult` whose detail is written by code: locations and
well-formed fact IDs only, never the offending text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Final

from pydantic import BaseModel

from delivery_contracts.analyst_output import AnalystOutput, Statement, SuspectedInjection
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import FactRegistry
from delivery_contracts.signals import FactCitation
from delivery_copilot.domain.checks import CheckResult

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
_RECORD_ID: Final = re.compile(r"\b[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b")
"""A record ID: capital letter first, at least one hyphen (``MS-03``, ``SIG-005-002``)."""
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


def _without_allowed(text: str) -> str:
    for pattern in (FACT_TOKEN, _QUOTED, _RECORD_ID, _ANCHOR_ID):
        text = pattern.sub(" ", text)
    return text


def no_literal_numbers(texts: Iterable[ProseText]) -> CheckResult:
    """Check that no prose holds a number the agent wrote itself.

    Fails with ``number_mismatch``, naming each location that holds a digit outside a fact
    token, a quote, a record ID or a rating anchor ID.
    """
    failing = [t.location for t in texts if _DIGIT.search(_without_allowed(t.text))]
    if not failing:
        return CheckResult.ok(NO_LITERAL_NUMBERS)
    detail = f"literal numbers written by the agent in: {', '.join(dict.fromkeys(failing))}"
    return CheckResult.failed(NO_LITERAL_NUMBERS, ErrorType.NUMBER_MISMATCH, detail)


def fact_ids_known(texts: Iterable[ProseText], registry: FactRegistry) -> CheckResult:
    """Check that every fact token is well formed and every cited fact is registered.

    Fails with ``wrong_citation``, naming each unknown fact ID with its locations and each
    location holding a malformed token (whose text is never echoed).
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
    if unknown:
        named = ", ".join(f"{fid} (in {', '.join(where)})" for fid, where in unknown.items())
        problems.append(f"fact IDs not in the run's Fact Registry: {named}")
    if malformed:
        problems.append(f"malformed fact tokens in: {', '.join(dict.fromkeys(malformed))}")
    return CheckResult.failed(FACT_IDS_KNOWN, ErrorType.WRONG_CITATION, "; ".join(problems))
