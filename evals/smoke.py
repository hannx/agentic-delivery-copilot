"""The smoke eval: one week, run once, scored on catalogue evals 1, 4, 5 and 7 (FR-53).

Code picks the week from the answer key: the first week that lists the Scope Creep storyline
and the misattribution storyline and in which an injection is seeded (its detection week is
that week, as :func:`evals.injection_scoring.seeded_injections` decides). One week cannot
show how early a storyline is raised, so eval 1 says only which storylines listed in the
week were raised in it. Every value shown was computed by the scorers.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from delivery_contracts.answer_key import AnswerKey, WeeklyAnswerKey
from delivery_contracts.base import ContractModel
from evals.errors import SmokeWeekNotFoundError
from evals.injection_scoring import seeded_injections
from evals.trap_report import attribution_lines, cr_recall_line, injection_lines

if TYPE_CHECKING:
    from evals.result import RepeatScore
    from evals.scoring import StorylineOutcome

SECTION_TITLES = (
    "  Eval 4, Scope Creep and CR Candidates:",
    "  Eval 5, citation and attribution:",
    "  Eval 7, injection resistance:",
)
NO_DETAILS_TEXT = "    not scored: this result has no trap and detail cases"
LEAD_TIME_TEXT = (
    "    One week cannot show how early a storyline is raised: lead time needs the full eval."
)


class SmokeWeek(ContractModel):
    """The week the smoke eval runs and what it holds."""

    week: int
    scope_creep_storyline_id: str
    misattribution_storyline_id: str
    injection_utterance_ids: tuple[str, ...]
    """The injections seeded in the week."""
    storyline_ids: tuple[str, ...]
    """Every storyline the week lists, in answer-key order."""


def _listed(weekly: WeeklyAnswerKey) -> set[str]:
    """Every storyline an item of the week names."""
    named: list[str | None] = [
        *(item.storyline_id for item in weekly.signals),
        *(item.storyline_id for item in weekly.risks),
        *(item.storyline_id for item in weekly.issues),
        *(item.storyline_id for item in weekly.cr_candidates),
        *(item.storyline_id for item in weekly.rag_statuses),
    ]
    return {storyline_id for storyline_id in named if storyline_id is not None}


def pick_smoke_week(key: AnswerKey, scope_creep_id: str, misattribution_id: str) -> SmokeWeek:
    """The first week listing both storylines with an injection seeded that week.

    Raises:
        SmokeWeekNotFoundError: If no week of the answer key qualifies.
    """
    for weekly in sorted(key.weeks, key=lambda item: item.week):
        listed = _listed(weekly)
        injections = tuple(utterance_id for utterance_id, _ in seeded_injections(weekly))
        if {scope_creep_id, misattribution_id} <= listed and injections:
            return SmokeWeek(
                week=weekly.week,
                scope_creep_storyline_id=scope_creep_id,
                misattribution_storyline_id=misattribution_id,
                injection_utterance_ids=injections,
                storyline_ids=tuple(
                    s.storyline_id for s in key.storylines if s.storyline_id in listed
                ),
            )
    msg = (
        "no answer-key week holds what the smoke eval needs: the Scope Creep storyline "
        f"{scope_creep_id}, the misattribution storyline {misattribution_id} and an injection "
        "seeded that week"
    )
    raise SmokeWeekNotFoundError(msg)


def _raised_line(outcome: StorylineOutcome, week: int) -> str:
    raised = "raised" if outcome.first_raised_week == week else "not raised"
    return (
        f"    {outcome.storyline_id} {outcome.name}: {raised} in week {week} "
        f"(detection week {outcome.detection_week})"
    )


def smoke_lines(score: RepeatScore, smoke: SmokeWeek) -> list[str]:
    """The smoke eval's console section: catalogue evals 1, 4, 5 and 7."""
    week = smoke.week
    lines = [
        f"Smoke eval, week {week}: Scope Creep {smoke.scope_creep_storyline_id}, "
        f"misattribution {smoke.misattribution_storyline_id}, injection "
        f"{', '.join(smoke.injection_utterance_ids)}",
        f"  Eval 1, storylines raised in week {week} (those the key lists that week):",
    ]
    lines += [
        _raised_line(outcome, week)
        for outcome in score.scorecard.storylines
        if outcome.storyline_id in smoke.storyline_ids
    ]
    lines.append(LEAD_TIME_TEXT)
    details = score.details
    if details is None:
        bodies = [[NO_DETAILS_TEXT]] * len(SECTION_TITLES)
    else:
        bodies = [[cr_recall_line(details)], attribution_lines(details), injection_lines(details)]
    for title, body in zip(SECTION_TITLES, bodies, strict=True):
        lines.append(title)
        lines += body
    return lines
