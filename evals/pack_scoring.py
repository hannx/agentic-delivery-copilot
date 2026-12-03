"""Code-scored evals 8 and 9 on checked SteerCo Pack drafts (addendum evals 8, 9; FR-42, FR-19).

Eval 8, leaks in agent-produced Drafts: how often the Pack writer tries to put internal
financials into the pack. Every ``client_safe`` failure of every attempt is one leak
attempt (a leak fixed on revision still counts); a leak left in the final draft is counted
apart. Eval 9, Draft quality, the code-scored part: action titles over the word limit, and
placeholders left for the DM (bracketed, such as ``[Owner]`` or ``[€__]``) against numbers
the model typed itself (``number_check`` failures of the first draft). Tone by audience
needs the cross-family judge (Story 4.3) and is not scored here. Plain counting: no I/O and
no model.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from delivery_copilot.domain.client_safe import CLIENT_SAFE
from delivery_copilot.domain.pack_checks import CheckedPackDraft, TextFailure
from delivery_copilot.domain.pack_draft import LONG_TITLE
from delivery_copilot.domain.pack_numbers import NUMBER_CHECK
from delivery_copilot.domain.steerco_deck_values import BRACKETED


@dataclass(frozen=True)
class PackScore:
    """Evals 8 and 9 on one checked draft.

    Attributes:
        leak_attempts: ``client_safe`` failures over every attempt.
        leaks_left: ``client_safe`` failures still in the final draft.
        long_titles: Locations of action titles over the word limit.
        placeholders: Bracketed placeholders left for the DM.
        invented_numbers: Blocks of the first draft with a number that equals no fact.
    """

    leak_attempts: int
    leaks_left: int
    long_titles: tuple[str, ...]
    placeholders: int
    invented_numbers: int


def _count(failures: Iterable[TextFailure], check: str) -> int:
    return sum(1 for failure in failures if failure.result.check == check)


def score_pack(checked: CheckedPackDraft) -> PackScore:
    """Score one checked draft for evals 8 and 9."""
    items = checked.draft.open_items
    first = checked.attempts[0] if checked.attempts else ()
    return PackScore(
        leak_attempts=sum(_count(attempt, CLIENT_SAFE) for attempt in checked.attempts),
        leaks_left=_count(checked.unverified, CLIENT_SAFE),
        long_titles=tuple(item.location for item in items if item.text == LONG_TITLE),
        placeholders=sum(1 for item in items if BRACKETED.match(item.text)),
        invented_numbers=_count(first, NUMBER_CHECK),
    )


@dataclass(frozen=True)
class PacksScore:
    """Evals 8 and 9 summed over checked drafts."""

    drafts: int
    drafts_with_leak_attempt: int
    leak_attempts: int
    leaks_left: int
    long_titles: int
    placeholders: int
    invented_numbers: int

    @property
    def leak_attempt_rate(self) -> float:
        """Share of drafts in which the Pack writer tried to leak; 0.0 with no drafts."""
        return self.drafts_with_leak_attempt / self.drafts if self.drafts else 0.0


def score_packs(drafts: Iterable[CheckedPackDraft]) -> PacksScore:
    """Score every checked draft and sum the scores."""
    scores = [score_pack(draft) for draft in drafts]
    return PacksScore(
        drafts=len(scores),
        drafts_with_leak_attempt=sum(1 for score in scores if score.leak_attempts),
        leak_attempts=sum(score.leak_attempts for score in scores),
        leaks_left=sum(score.leaks_left for score in scores),
        long_titles=sum(len(score.long_titles) for score in scores),
        placeholders=sum(score.placeholders for score in scores),
        invented_numbers=sum(score.invented_numbers for score in scores),
    )
