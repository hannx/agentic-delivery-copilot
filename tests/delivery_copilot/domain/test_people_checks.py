"""A Claim neither names nor evaluates a person (G-1, Story 3.9)."""

from __future__ import annotations

import pytest

from delivery_contracts.error_log import ErrorType
from delivery_contracts.name_pools import FIRST_NAMES, LAST_NAMES
from delivery_copilot.domain.people_checks import (
    PERSON_NAMES,
    mask_person_names,
    no_person_evaluated,
    no_person_named,
)


def test_the_names_are_both_pools() -> None:
    assert frozenset((*FIRST_NAMES, *LAST_NAMES)) == PERSON_NAMES


@pytest.mark.parametrize(
    "text",
    [
        "Nell says the extract is late",
        "INT-877 waits on Hartwell",
        'The lead said "Hello, Nell here"',  # quotes included: shown on the page too
        "mara says the extract is late",  # any case
        "MARA SAYS THE EXTRACT IS LATE",
        "Write to ada.ashgrove@example.com",  # inside an email address
    ],
)
def test_a_pool_name_as_a_capitalised_word_fails(text: str) -> None:
    result = no_person_named(text)
    assert result.error_type is ErrorType.PERSON_NAMED
    assert result.check == "no_person_named"
    assert result.detail == "the Claim names a person"
    assert "Nell" not in result.detail


@pytest.mark.parametrize(
    "text",
    [
        "The Integration Architect says the gateway is late",
        "INT-877 runs on margin_vs_plan.program",
        "Nellie and Nells are other words",
    ],
)
def test_roles_and_other_words_pass(text: str) -> None:
    assert no_person_named(text).passed


@pytest.mark.parametrize(
    "text",
    [
        "The Workstream Lead is incompetent",
        "The developer dropped the ball on INT-1",
        "The tester is UNDERPERFORMING",
        "The lead should be replaced",
    ],
)
def test_a_person_judging_phrase_fails(text: str) -> None:
    result = no_person_evaluated(text)
    assert result.error_type is ErrorType.PERSON_EVALUATED
    assert result.detail == "the Claim evaluates a person"


@pytest.mark.parametrize(
    "text",
    [
        "INT-1 is blocked and the load may slip",
        'The lead said "we were careless with the cutover plan"',  # a quote is checked as said
        "The blameless review found no gap",
        '"" is empty and the plan is late',  # an empty quote removes nothing
    ],
)
def test_plain_wording_and_quotes_pass(text: str) -> None:
    assert no_person_evaluated(text).passed


@pytest.mark.parametrize(
    "text",
    [
        'The lead said "the vendor is to blame" and the vendor is to blame',
        '"" The lead is to blame',
    ],
)
def test_unquoted_judging_wording_fails_whatever_is_quoted(text: str) -> None:
    assert no_person_evaluated(text).error_type is ErrorType.PERSON_EVALUATED


def test_each_pool_name_is_masked_in_any_case() -> None:
    text = 'Nell said "MARA knows"; write to ada.ashgrove@example.com, not Nellie'
    assert mask_person_names(text) == (
        '[PERSON] said "[PERSON] knows"; write to [PERSON].[PERSON]@example.com, not Nellie'
    )
    assert no_person_named(mask_person_names(text)).passed
