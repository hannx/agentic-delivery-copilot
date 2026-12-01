"""An analyst's Claims: found by location, revised in place, kept when unverified (Story 3.9).

A Claim is one :class:`Statement` of an analyst's output, or one suspected-injection reason,
at its location in the output (``raid_entries[0].likelihood.reason``), with the Citations
behind it (an injection's reason cites its source). The verification gate checks every Claim
(:mod:`delivery_copilot.domain.claim_checks`) and sends failing ones back to the analyst; code
puts each revised Claim in place by location (:func:`apply_claim_revisions`), so a revision
can never drop or reorder another Claim. A Claim that still fails is kept, as an
:class:`UnverifiedClaim` with the failed checks and a note; sections find its verdict by its
text and Citations (:class:`ClaimIndex`): equal text and Citations give equal check results.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Collection, Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Final

from pydantic import BaseModel, ValidationError

from delivery_contracts.analyst_output import (
    AnalystOutput,
    Basis,
    SourceTextCitation,
    Statement,
    SuspectedInjection,
)
from delivery_contracts.claim_revision import RevisedClaim
from delivery_contracts.signals import Citation, UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.checks import CheckResult

if TYPE_CHECKING:
    from delivery_copilot.domain.agent_run import AgentPartResult

logger = logging.getLogger(__name__)

INJECTION_REASON: Final = "reason"
"""The field of a suspected injection that holds the analyst's Claim."""
_STEP: Final = re.compile(r"\.?([a-z_][a-z0-9_]*)|\[(\d+)\]")
"""One step of a location: a field name or a list index."""

ClaimKey = tuple[str, tuple[Citation, ...]]
"""A Claim as sections find it: its text and its Citations."""


@dataclass(frozen=True)
class Claim:
    """One thing an analyst said, where it said it and the evidence it cited.

    Attributes:
        location: Path of the Claim in the output, e.g. ``signals[0].reason``.
        text: The Claim as the analyst wrote it.
        citations: Its Citations; a suspected injection's reason cites its source.
        basis: Its basis label; None for a suspected-injection reason.
    """

    location: str
    text: str
    citations: tuple[Citation, ...] = ()
    basis: Basis | None = None

    @property
    def key(self) -> ClaimKey:
        """The Claim's text and Citations, by which sections find its verdict."""
        return (self.text, self.citations)

    @property
    def is_injection_reason(self) -> bool:
        """Whether the Claim is a suspected-injection reason rather than a Statement."""
        return self.basis is None


def _walk(value: object, path: str) -> Iterator[Claim]:
    if isinstance(value, Statement):
        yield Claim(path, value.text, value.citations, value.basis)
    elif isinstance(value, SuspectedInjection):
        yield Claim(f"{path}.{INJECTION_REASON}", value.reason, (value.source,))
    elif isinstance(value, BaseModel):
        for name in type(value).model_fields:
            yield from _walk(getattr(value, name), f"{path}.{name}" if path else name)
    elif isinstance(value, tuple):
        for index, item in enumerate(value):
            yield from _walk(item, f"{path}[{index}]")


def analyst_claims(output: AnalystOutput) -> tuple[Claim, ...]:
    """Return every Statement and suspected-injection reason of ``output``, in order."""
    return tuple(_walk(output, ""))


def _steps(location: str) -> list[str | int]:
    steps: list[str | int] = []
    for match in _STEP.finditer(location):
        name, index = match.groups()
        steps.append(name if name is not None else int(index))
    return steps


def _at(data: object, steps: Iterable[str | int]) -> dict[str, object]:
    for step in steps:
        if isinstance(step, int):
            if not isinstance(data, list):  # pragma: no cover - locations come from the output
                raise TypeError(step)
            data = data[step]
        else:
            if not isinstance(data, dict):  # pragma: no cover - locations come from the output
                raise TypeError(step)
            data = data[step]
    if not isinstance(data, dict):  # pragma: no cover - a Claim is a Statement or an injection
        msg = "a Claim location names a Statement or an injection"
        raise TypeError(msg)
    return data


def _injection_source(citations: tuple[Citation, ...]) -> SourceTextCitation | None:
    """The source a revised injection reason cites; None when it cites none.

    Raises:
        ValueError: If it cites anything but one Work Item or utterance.
    """
    if not citations:
        return None
    if len(citations) == 1 and isinstance(citations[0], WorkItemCitation | UtteranceCitation):
        return citations[0]
    msg = "a suspected injection cites exactly one Work Item or utterance"
    raise ValueError(msg)


def _revised[M: AnalystOutput](output: M, claim: Claim, revision: RevisedClaim) -> M:
    """``output`` with ``claim`` replaced by ``revision``.

    Raises:
        ValueError: If the result does not validate (pydantic's ValidationError included).
    """
    data = output.model_dump(mode="json")
    steps = _steps(claim.location)
    citations = [citation.model_dump(mode="json") for citation in revision.citations]
    if claim.is_injection_reason:
        injection = _at(data, steps[:-1])
        injection[INJECTION_REASON] = revision.text
        source = _injection_source(revision.citations)
        if source is not None:
            injection["source"] = source.model_dump(mode="json")
    else:
        statement = _at(data, steps)
        statement["text"] = revision.text
        statement["citations"] = citations
    return type(output).model_validate(data)


def apply_claim_revisions[M: AnalystOutput](
    output: M, revisions: Iterable[RevisedClaim], locations: Collection[str]
) -> M:
    """Return ``output`` with each revised Claim put in place at its location.

    A revision is applied only at one of ``locations`` (the failing Claims) and only once per
    location; a Statement keeps its basis label and its ``answers_request``. A revision whose
    result does not validate, or that drops every Citation of a Claim that had some (so it
    could no longer be checked against its evidence), is dropped; every Claim not revised
    stays as it was. How many revisions were dropped is logged, as a count only.
    """
    claims = {claim.location: claim for claim in analyst_claims(output)}
    done: set[str] = set()
    current = output
    dropped = 0
    for revision in revisions:
        claim = claims.get(revision.location)
        if claim is None or revision.location not in locations or revision.location in done:
            dropped += 1
            continue
        done.add(revision.location)
        if claim.citations and not revision.citations and not claim.is_injection_reason:
            dropped += 1
            continue
        try:
            current = _revised(current, claim, revision)
        except (ValidationError, ValueError):
            dropped += 1
    if dropped:
        logger.info("claim revisions dropped: %d", dropped, extra={"dropped_count": dropped})
    return current


@dataclass(frozen=True)
class UnverifiedClaim:
    """A Claim that still failed a check after the revise loop; it is kept, never dropped.

    Attributes:
        claim: The Claim as it stands in the gated output.
        failed: The checks it failed on its last check.
        note: Why it was not revised further, when the loop stopped early; None otherwise.
    """

    claim: Claim
    failed: tuple[CheckResult, ...]
    note: str | None = None

    @property
    def reason(self) -> str:
        """Why the Claim is unverified: each failed check's detail, then the note."""
        details = [f"{result.check}: {result.detail}" for result in self.failed]
        if self.note is not None:
            details.append(self.note)
        return "; ".join(details)


@dataclass(frozen=True)
class ClaimIndex:
    """The unverified Claims of a run, found by text and Citations."""

    reasons: Mapping[ClaimKey, str] = field(default_factory=dict)

    def reason(self, text: str, citations: tuple[Citation, ...]) -> str | None:
        """Why the Claim with this text and these Citations is unverified; None if verified."""
        return self.reasons.get((text, citations))

    def statement(self, statement: Statement) -> str | None:
        """Why ``statement`` is unverified; None if it is verified."""
        return self.reason(statement.text, statement.citations)

    def injection(self, injection: SuspectedInjection) -> str | None:
        """Why the reason of ``injection`` is unverified; None if it is verified."""
        return self.reason(injection.reason, (injection.source,))


def unverified_index(*parts: AgentPartResult | None) -> ClaimIndex:
    """Return the unverified Claims of ``parts`` (None parts skipped), first reason first."""
    reasons: dict[ClaimKey, str] = {}
    for part in parts:
        if part is None:
            continue
        for unverified in part.unverified_claims:
            reasons.setdefault(unverified.claim.key, unverified.reason)
    return ClaimIndex(reasons)
