"""The number check: every number typed in client text traces to a fact (FR-42, G-8).

Each numeric token (dates and IDs excluded, :func:`numeric_tokens`) must equal a registered
fact of its kind to rounding. A mismatch is shown with the pack value next to a source value:
the client-safe fact of the same kind the block cites, if any, else the one closest in value,
so the detail, which
goes back to the Pack writer, never carries an internal figure. A number equal to an internal
fact passes this check; the client-safe check reports it as a leak.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Final

from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactAudience, FactRegistry
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.facts import format_value
from delivery_copilot.domain.number_checks import ProseText
from delivery_copilot.domain.numeric_tokens import (
    NumericToken,
    equal_to_rounding,
    numeric_tokens,
    same_kind,
    shown_value,
)

NUMBER_CHECK: Final = "number_check"


@dataclass(frozen=True)
class NumberMismatch:
    """A typed number that equals no fact of its kind, and the nearest source value.

    Attributes:
        location: Where the number is.
        pack_value: The number as written.
        source_value: The cited, else the nearest, client-safe fact of the same kind, as
            shown; None if none.
        fact_id: That fact's ID; None if none.
    """

    location: str
    pack_value: str
    source_value: str | None = None
    fact_id: str | None = None

    @property
    def detail(self) -> str:
        """The mismatch as the check's detail names it."""
        start = f"{self.location}: pack value {self.pack_value}"
        if self.fact_id is None:
            return f"{start}; no client-safe fact of that kind"
        return f"{start}; nearest source value {self.source_value} ({self.fact_id})"


def _nearest(token: NumericToken, facts: Iterable[Fact]) -> Fact | None:
    candidates = [
        fact
        for fact in facts
        if fact.audience is FactAudience.CLIENT_SAFE and same_kind(token, fact)
    ]
    if not candidates:
        return None
    return min(candidates, key=lambda fact: abs(shown_value(fact) - token.value))


def _source(token: NumericToken, text: ProseText, registry: FactRegistry) -> Fact | None:
    """The fact cited by the block of the same kind, client-safe; else the nearest."""
    cited = (registry.get(fid) for fid in text.cited_fact_ids if fid in registry)
    for fact in cited:
        if fact.audience is FactAudience.CLIENT_SAFE and same_kind(token, fact):
            return fact
    return _nearest(token, tuple(registry))


def _mismatches(text: ProseText, registry: FactRegistry) -> Iterator[NumberMismatch]:
    facts = tuple(registry)
    for token in numeric_tokens(text.text):
        if any(equal_to_rounding(token, fact) for fact in facts):
            continue
        nearest = _source(token, text, registry)
        if nearest is None:
            yield NumberMismatch(text.location, token.text)
        else:
            shown = format_value(nearest.value, nearest.unit, nearest.currency)
            yield NumberMismatch(text.location, token.text, shown.text, nearest.fact_id)


def number_mismatches(
    texts: Iterable[ProseText], registry: FactRegistry
) -> tuple[NumberMismatch, ...]:
    """Return every typed number of ``texts`` that equals no registered fact, in order."""
    return tuple(mismatch for text in texts for mismatch in _mismatches(text, registry))


def check_numbers(texts: Iterable[ProseText], registry: FactRegistry) -> CheckResult:
    """Check that every typed number equals a registered fact of its kind to rounding.

    Fails with ``number_mismatch``, naming each mismatch with its location, the pack value
    and the nearest client-safe source value with its fact ID.
    """
    mismatches = number_mismatches(texts, registry)
    if not mismatches:
        return CheckResult.ok(NUMBER_CHECK)
    detail = "; ".join(mismatch.detail for mismatch in mismatches)
    return CheckResult.failed(NUMBER_CHECK, ErrorType.NUMBER_MISMATCH, detail)
