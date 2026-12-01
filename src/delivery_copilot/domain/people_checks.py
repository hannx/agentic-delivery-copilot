"""Checks that a Claim neither names nor evaluates a person (G-1, Story 3.9).

The Run Report talks about records and roles, never about people. Two pure checks:

- :func:`no_person_named`: no first or last name of the committed name pools
  (:mod:`delivery_contracts.name_pools`), as a whole letter-only word in any case (so also
  inside an email address), anywhere in the Claim, quotes included (a quote is shown on the
  page too). :func:`mask_person_names` replaces each such name with ``[PERSON]``.
- :func:`no_person_evaluated`: none of a fixed list of person-judging phrases outside quotes
  (a verbatim quote of what someone said is checked against its source instead).

Details are written by code and never echo the matched name or phrase. The phrase list
catches plain wording only; the model-based support verifier (Story 3.10) and the Critic
(Phase 2) are the backstop.
"""

from __future__ import annotations

import re
from typing import Final

from delivery_contracts.error_log import ErrorType
from delivery_contracts.name_pools import FIRST_NAMES, LAST_NAMES
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.number_checks import without_quotes

NO_PERSON_NAMED: Final = "no_person_named"
NO_PERSON_EVALUATED: Final = "no_person_evaluated"

PERSON_NAMES: Final = frozenset((*FIRST_NAMES, *LAST_NAMES))
"""Every name a generated person can carry."""
PERSON_MASK: Final = "[PERSON]"
"""What a pool name is replaced with in a Claim shown unverified."""
_LOWER_NAMES: Final = frozenset(name.casefold() for name in PERSON_NAMES)
PERSON_JUDGING_PHRASES: Final = (
    "incompetent",
    "lazy",
    "underperforming",
    "underperformer",
    "underperforms",
    "poor performer",
    "low performer",
    "performing poorly",
    "performs poorly",
    "not pulling their weight",
    "dropped the ball",
    "to blame",
    "is at fault",
    "careless",
    "negligent",
    "sloppy",
    "should be fired",
    "should be replaced",
    "lacks the skills",
    "not up to the job",
    "out of their depth",
    "cannot be trusted",
)
"""Wording that judges a person rather than describing a record or a role."""
_LETTER_WORD: Final = re.compile(r"[^\W\d_]+")
"""A whole word of letters only: ``ada.ashgrove@example.com`` holds ``ada`` and ``ashgrove``."""
_JUDGING: Final = re.compile(
    r"\b(?:" + "|".join(re.escape(phrase) for phrase in PERSON_JUDGING_PHRASES) + r")\b",
    re.IGNORECASE,
)


def no_person_named(text: str) -> CheckResult:
    """Check that ``text`` names no person of the name pools; fails with ``person_named``."""
    if any(word.casefold() in _LOWER_NAMES for word in _LETTER_WORD.findall(text)):
        return CheckResult.failed(
            NO_PERSON_NAMED, ErrorType.PERSON_NAMED, "the Claim names a person"
        )
    return CheckResult.ok(NO_PERSON_NAMED)


def mask_person_names(text: str) -> str:
    """Return ``text`` with each pool name (as :func:`no_person_named` finds it) masked."""
    return _LETTER_WORD.sub(
        lambda m: PERSON_MASK if m.group(0).casefold() in _LOWER_NAMES else m.group(0), text
    )


def no_person_evaluated(text: str) -> CheckResult:
    """Check that ``text`` judges no person outside quotes; fails with ``person_evaluated``."""
    if _JUDGING.search(without_quotes(text)):
        return CheckResult.failed(
            NO_PERSON_EVALUATED, ErrorType.PERSON_EVALUATED, "the Claim evaluates a person"
        )
    return CheckResult.ok(NO_PERSON_EVALUATED)
