"""Quadratic-weighted Cohen's kappa and the threshold rule, against values worked out by hand.

kappa = 1 - n * sum((a_i - b_i)^2) / sum_i sum_j (a_i - b_j)^2
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction

import pytest

from evals.judge.calibration import Calibration, quadratic_weighted_kappa, shown, threshold_block
from evals.judge.rubrics import RubricId
from evals.settings import JudgeSettings


@pytest.mark.parametrize(
    ("author", "judge", "expected"),
    [
        # Perfect: every difference is 0, so 1 - 0.
        ([1, 3, 5], [1, 3, 5], Fraction(1)),
        # Opposite: 2 * (16 + 16) = 64; pairs (1,5) (1,1) (5,5) (5,1) = 16 + 0 + 0 + 16 = 32;
        # 1 - 64/32 = -1.
        ([1, 5], [5, 1], Fraction(-1)),
        # Chance: 4 * (0 + 16 + 16 + 0) = 128; 8 of the 16 pairs differ by 4: 8 * 16 = 128; 0.
        ([1, 1, 5, 5], [1, 5, 1, 5], Fraction(0)),
        # Mixed: 5 * 1 = 5; against 1,2,3,4,4 the rows give 23 + 10 + 7 + 14 + 31 = 85;
        # 1 - 5/85 = 80/85 = 16/17.
        ([1, 2, 3, 4, 5], [1, 2, 3, 4, 4], Fraction(16, 17)),
    ],
)
def test_kappa_equals_the_hand_checked_value(
    author: list[int], judge: list[int], expected: Fraction
) -> None:
    assert quadratic_weighted_kappa(list(zip(author, judge, strict=True))) == expected


def test_kappa_is_undefined_without_variation_or_examples() -> None:
    assert quadratic_weighted_kappa([(4, 4), (4, 4)]) is None
    assert quadratic_weighted_kappa([]) is None


def _calibration(
    kappa: Fraction | None, compared: int, *, pending: int = 0, not_scored: int = 0
) -> Calibration:
    return Calibration(
        rubric=RubricId.CLAIM_SUPPORT,
        kappa=kappa,
        compared=compared,
        pending=pending,
        not_scored=not_scored,
        outdated=0,
    )


def test_a_threshold_needs_kappa_of_at_least_0_6_and_15_labelled_examples() -> None:
    settings = JudgeSettings()

    assert threshold_block(_calibration(Fraction(3, 5), 15), settings) is None
    assert "14 labelled" in (threshold_block(_calibration(Fraction(9, 10), 14), settings) or "")
    below = threshold_block(_calibration(Fraction(59999, 100000), 16), settings)
    assert below is not None
    assert "0.6" in below
    assert "not measurable" in (threshold_block(_calibration(None, 16), settings) or "")
    unfinished = threshold_block(_calibration(Fraction(9, 10), 16, pending=1), settings)
    assert unfinished is not None
    assert "unfinished" in unfinished


@pytest.mark.parametrize(
    ("value", "threshold", "expected"),
    [
        (Fraction(59999, 100000), "0.6", "0.59999"),  # 0.60 would look like a pass
        (Fraction(598, 1000), "0.6", "0.598"),
        (Fraction(3, 5), "0.6", "0.60"),
        (Fraction(2, 3), "0.6", "0.67"),
        (Fraction(-1, 2), "0.6", "-0.50"),
        (Fraction(1199, 300), "4", "3.997"),  # 3.99666... is below 4
        (Fraction(605, 1000), "0.605", "0.61"),
    ],
)
def test_a_value_is_never_shown_on_the_passing_side_of_a_threshold_it_fails(
    value: Fraction, threshold: str, expected: str
) -> None:
    text = shown(value, Decimal(threshold))

    assert (Fraction(text) >= Fraction(threshold)) == (value >= Fraction(threshold))
    assert text == expected
