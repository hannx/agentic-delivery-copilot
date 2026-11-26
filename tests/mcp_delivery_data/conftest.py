"""Shared helpers for the generator tests: the denylist of real names and companies."""

from __future__ import annotations

import re
from collections.abc import Callable

import pytest

REAL_NAMES = (
    "Elon Musk",
    "Bill Gates",
    "Steve Jobs",
    "Jeff Bezos",
    "Tim Cook",
    "Satya Nadella",
    "Mark Zuckerberg",
    "Warren Buffett",
    "Larry Page",
    "Sundar Pichai",
)
"""Well-known real people who must never appear in generated data."""

REAL_COMPANIES = (
    "Microsoft",
    "Google",
    "Amazon",
    "Apple",
    "Oracle",
    "SAP",
    "Accenture",
    "Deloitte",
    "EPAM",
    "IBM",
    "Northwind",
    "Contoso",
    "Fabrikam",
)
"""Real companies and well-known sample companies that must never appear in generated data."""

_DENYLIST = re.compile(
    r"\b(" + "|".join(re.escape(term) for term in (*REAL_NAMES, *REAL_COMPANIES)) + r")\b",
    re.IGNORECASE,
)


def denylisted_terms(text: str) -> list[str]:
    """Return every denylisted name or company found in ``text`` as a whole word."""
    return [match.group(0) for match in _DENYLIST.finditer(text)]


@pytest.fixture
def find_denylisted() -> Callable[[str], list[str]]:
    """Return the matcher that finds denylisted real names and companies in text."""
    return denylisted_terms
