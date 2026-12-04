"""How far the judge agrees with the author, and whether a threshold may be used (FR-51).

Agreement is the quadratic-weighted Cohen's kappa of the author's labels and the judge's
scores, per rubric, in exact fractions. Rounding happens once, for display
(:func:`shown`), and never moves a value across the threshold it is compared with.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from typing import Final

from evals.judge.examples import JudgeData
from evals.judge.rubrics import Rubric, RubricId, RubricStatus
from evals.settings import JudgeSettings

SHOWN_PLACES: Final = 2
NOT_MEASURABLE: Final = "not measurable"


def quadratic_weighted_kappa(pairs: Sequence[tuple[int, int]]) -> Fraction | None:
    """Return the agreement of paired scores; None when they do not vary.

    1 is perfect agreement, 0 what chance gives, below 0 worse than chance.
    """
    expected = sum((a - b) ** 2 for a, _ in pairs for _, b in pairs)
    if expected == 0:
        return None
    observed = sum((a - b) ** 2 for a, b in pairs)
    return 1 - Fraction(len(pairs) * observed, expected)


def shown(value: Fraction, threshold: Decimal) -> str:
    """``value`` rounded to two decimals, or to as many as keep it on its side of ``threshold``."""
    limit = Fraction(threshold)
    places = SHOWN_PLACES
    while True:
        rounded = math.floor(value * 10**places + Fraction(1, 2))
        if (Fraction(rounded, 10**places) >= limit) == (value >= limit):
            return f"{Decimal(rounded).scaleb(-places):f}"
        places += 1


@dataclass(frozen=True)
class Calibration:
    """The judge's agreement with the author on one rubric.

    Attributes:
        rubric: The rubric.
        kappa: The agreement; None when the scores do not vary.
        compared: Examples with both a label and a judge score: the n of kappa.
        pending: Labelled examples the judge has not been asked about yet.
        not_scored: Labelled examples the judge gave no valid score.
        outdated: Labels that do not count because the rubric's text changed after them.
        approved: Whether the owner approved the rubric's text.
    """

    rubric: RubricId
    kappa: Fraction | None
    compared: int
    pending: int
    not_scored: int
    outdated: int
    approved: bool

    @property
    def labelled(self) -> int:
        """Examples the author labelled with the current rubric text."""
        return self.compared + self.pending + self.not_scored

    def kappa_text(self, settings: JudgeSettings) -> str:
        """The agreement for display."""
        return NOT_MEASURABLE if self.kappa is None else shown(self.kappa, settings.min_kappa)


def calibrate(rubric: Rubric, data: JudgeData, judge_version: str) -> Calibration:
    """Compare the author's labels with the judge's scores, both of the current versions."""
    ids = {item.example_id for item in data.examples if item.item.rubric is rubric.rubric_id}
    mine = [label for label in data.labels if label.example_id in ids]
    labels = {
        label.example_id: label.score for label in mine if label.rubric_version == rubric.version
    }
    records = {
        record.item_id: record
        for record in data.scores
        if record.is_current(rubric.version, judge_version)
    }
    pairs = [
        (score, records[example_id].score)
        for example_id, score in labels.items()
        if example_id in records
    ]
    scored = [(author, judge) for author, judge in pairs if judge is not None]
    return Calibration(
        rubric=rubric.rubric_id,
        kappa=quadratic_weighted_kappa(scored),
        compared=len(scored),
        pending=len(labels) - len(pairs),
        not_scored=len(pairs) - len(scored),
        outdated=len({label.example_id for label in mine} - labels.keys()),
        approved=rubric.status is RubricStatus.APPROVED,
    )


def threshold_block(calibration: Calibration, settings: JudgeSettings) -> str | None:
    """Why no pass or fail may be given on this rubric; None when it may."""
    if not calibration.approved:
        return "the rubric is still a draft: the owner has to approve it"
    if calibration.pending:
        return f"calibration is unfinished: {calibration.pending} labelled examples to score"
    if calibration.compared < settings.min_examples:
        return (
            f"{calibration.compared} labelled examples with a judge score, "
            f"{settings.min_examples} needed"
        )
    if calibration.kappa is None:
        return f"kappa is {NOT_MEASURABLE}: the labels and scores do not vary"
    if calibration.kappa < Fraction(settings.min_kappa):
        return (
            f"kappa {calibration.kappa_text(settings)} is below {settings.min_kappa}: "
            "the judge does not agree with the author enough"
        )
    return None
