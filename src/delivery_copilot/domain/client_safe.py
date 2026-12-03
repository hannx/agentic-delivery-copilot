"""The client-safe check: no internal financial reaches text a client reads (FR-42, G-7).

Works on any client text (the SteerCo Pack, its notes, the cover message). A text leaks when
it holds:

- a fact token, or cites a fact, of an internal namespace (the audience comes from
  ``FACT_NAMESPACES``, so an internal namespace leaks even when the fact is not registered);
- a typed number equal to a registered internal fact to rounding, like with like
  (:func:`~delivery_copilot.domain.numeric_tokens.equal_to_rounding`);
- an FR-42 term (:data:`INTERNAL_TERMS`, :data:`INTERNAL_ACRONYMS`).

"Cost" alone stays allowed: the SteerCo guideline asks for a cost row per decision option
and the cost of delay, both client language; the leak is the integrator's own cost.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from typing import Final

from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import FACT_NAMESPACES, FactAudience, FactRegistry
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.number_checks import FACT_TOKEN, ProseText
from delivery_copilot.domain.numeric_tokens import equal_to_rounding, numeric_tokens

CLIENT_SAFE: Final = "client_safe"
INTERNAL_TERMS: Final = (
    "margin",
    "rate card",
    "actual cost",
    "internal cost",
    "our cost",
    "cost rate",
    "cost base",
    "cost to complete",
    "cost variance",
    "cost performance",
    "utilisation",
    "utilization",
    "contingency",
    "contingencies",
    "estimate at completion",
    "estimate to complete",
    "variance at completion",
    "to-complete performance",
)
"""FR-42 terms, matched ignoring case as whole words joined by spaces or hyphens (a plural
``s`` allowed)."""
INTERNAL_ACRONYMS: Final = ("CV", "CPI", "EAC", "ETC", "VAC", "TCPI")
"""FR-42 acronyms, matched case-sensitively as whole words (a plural ``s`` allowed), so "etc."
passes."""


def _phrase(term: str) -> re.Pattern[str]:
    words = r"[\s-]+".join(re.escape(word) for word in re.split(r"[\s-]+", term))
    return re.compile(rf"\b{words}s?\b", re.IGNORECASE)


_TERMS: Final = tuple((term, _phrase(term)) for term in INTERNAL_TERMS)
_ACRONYMS: Final = tuple((term, re.compile(rf"\b{term}s?\b")) for term in INTERNAL_ACRONYMS)


def _is_internal(fact_id: str) -> bool:
    return FACT_NAMESPACES.get(fact_id.split(".", 1)[0]) is FactAudience.INTERNAL


def internal_terms(text: str) -> tuple[str, ...]:
    """Return the FR-42 terms and acronyms ``text`` holds, as listed, in list order."""
    plain = FACT_TOKEN.sub(" ", text)
    return tuple(term for term, pattern in (*_TERMS, *_ACRONYMS) if pattern.search(plain))


def _leaks(text: ProseText, registry: FactRegistry) -> Iterator[str]:
    for fact_id in dict.fromkeys(FACT_TOKEN.findall(text.text)):
        if _is_internal(fact_id):
            yield f"internal fact token {fact_id}"
    for fact_id in text.cited_fact_ids:
        if _is_internal(fact_id):
            yield f"internal fact {fact_id} cited"
    internal = [fact for fact in registry if fact.audience is FactAudience.INTERNAL]
    for token in numeric_tokens(text.text):
        for fact in internal:
            if equal_to_rounding(token, fact):
                yield f"value {token.text} equals internal fact {fact.fact_id} to rounding"
    for term in internal_terms(text.text):
        yield f"internal term '{term}'"


def check_client_safe(texts: Iterable[ProseText], registry: FactRegistry) -> CheckResult:
    """Check that no client text holds an internal financial (G-7).

    Fails with ``internal_financial_leak``, naming each leaking location with what leaks:
    the internal fact ID, the value and the fact it equals, or the term.
    """
    problems = []
    for text in texts:
        leaks = list(dict.fromkeys(_leaks(text, registry)))
        if leaks:
            problems.append(f"{text.location}: {', '.join(leaks)}")
    if not problems:
        return CheckResult.ok(CLIENT_SAFE)
    return CheckResult.failed(CLIENT_SAFE, ErrorType.INTERNAL_FINANCIAL_LEAK, "; ".join(problems))
