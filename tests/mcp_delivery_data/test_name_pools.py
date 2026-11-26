"""Fictional name pools reused by generation (1.3) and redaction (3.3)."""

from __future__ import annotations

import re
from collections.abc import Callable

from mcp_delivery_data import name_pools
from mcp_delivery_data.name_pools import (
    COMPANY_NAMES,
    EMAIL_DOMAIN,
    FIRST_NAMES,
    LAST_NAMES,
    email_for,
)


def test_pools_are_large_enough_for_thirty_unique_people() -> None:
    assert len(set(FIRST_NAMES)) == len(FIRST_NAMES) >= 30
    assert len(set(LAST_NAMES)) == len(LAST_NAMES) >= 30
    assert len(set(COMPANY_NAMES)) == len(COMPANY_NAMES) >= 3


def test_pool_names_are_single_plain_words() -> None:
    for name in (*FIRST_NAMES, *LAST_NAMES):
        assert re.fullmatch(r"[A-Z][a-z]+", name), name


def test_email_domain_is_example_com() -> None:
    assert EMAIL_DOMAIN == "example.com"


def test_email_for_lowercases_first_and_last() -> None:
    assert email_for("Mara", "Quillon") == "mara.quillon@example.com"


def test_pools_avoid_real_names_and_companies(
    find_denylisted: Callable[[str], list[str]],
) -> None:
    people = [f"{first} {last}" for first in FIRST_NAMES for last in LAST_NAMES]
    for text in (*people, *COMPANY_NAMES):
        assert find_denylisted(text) == [], text


def test_denylist_matches_whole_words_in_any_case(
    find_denylisted: Callable[[str], list[str]],
) -> None:
    assert find_denylisted("met bill gates at sap") == ["bill gates", "sap"]
    assert find_denylisted("Sapphire Logistics") == []


def test_pools_are_public_tuples() -> None:
    assert isinstance(name_pools.FIRST_NAMES, tuple)
    assert isinstance(name_pools.LAST_NAMES, tuple)
    assert isinstance(name_pools.COMPANY_NAMES, tuple)
