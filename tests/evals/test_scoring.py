"""Eval scoring: detection lead time per storyline, precision, recall (FR-49, FR-50).

Every expected value below is worked out by hand from the small answer key built here.

The key has four weeks and four storylines:

- SL-A, detection week 2: its Signal (WI-A) is expected from week 2.
- SL-B, detection week 3: its Signal (WI-B) is expected from week 3.
- SL-C, detection week 2: its Signal (WI-C) is expected from week 2.
- SL-D, detection week 4: an early Signal (WI-D1, detected week 3) is expected from week 3,
  its main Signal (WI-D2) from week 4.
- One noise Signal (WI-N, no storyline) is expected from week 2.

The produced Signals:

- week 2: WI-A (matches SL-A) and WI-X (matches nothing: a false positive).
- weeks 3 and 4: WI-A, WI-C (SL-C, one week late) and WI-D1 (SL-D, one week early).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from unittest.mock import patch

import pytest

import evals.scoring
from delivery_contracts.answer_key import (
    AnswerKey,
    DataDefectType,
    ExpectedDataDefect,
    ExpectedSignal,
    FollowUpAnswer,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
    Storyline,
    WeeklyAnswerKey,
)
from delivery_contracts.signals import Signal, WorkItemCitation
from evals.scoring import Scorecard, StorylineStatus, score_eval
from evals.settings import Thresholds

THRESHOLDS = Thresholds(precision=Decimal("0.8"), recall=Decimal("0.7"), storylines_on_time=5)


def _expected(
    work_item_id: str, detection_week: int, storyline_id: str | None = None
) -> ExpectedSignal:
    return ExpectedSignal(
        storyline_id=storyline_id,
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(work_item_ids=(work_item_id,)),
        level=RiskLevel.HIGH,
        detection_week=detection_week,
        description=f"Expected finding on {work_item_id}",
    )


def _produced(
    week: int,
    work_item_id: str,
    ordinal: int = 1,
    category: SignalCategory = SignalCategory.RISK_AND_STATUS,
) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-{ordinal:03d}",
        category=category,
        anchors=SignalAnchors(work_item_ids=(work_item_id,)),
        citations=(WorkItemCitation(work_item_id=work_item_id),),
        week=week,
        level=RiskLevel.HIGH,
        description=f"Produced finding on {work_item_id}",
    )


SL_A = _expected("WI-A", 2, "SL-A")
SL_B = _expected("WI-B", 3, "SL-B")
SL_C = _expected("WI-C", 2, "SL-C")
SL_D_EARLY = _expected("WI-D1", 3, "SL-D")
SL_D_MAIN = _expected("WI-D2", 4, "SL-D")
NOISE = _expected("WI-N", 2)


def _key(weeks: Sequence[tuple[ExpectedSignal, ...]] | None = None) -> AnswerKey:
    lists = weeks or (
        (),
        (SL_A, SL_C, NOISE),
        (SL_A, SL_B, SL_C, SL_D_EARLY, NOISE),
        (SL_A, SL_B, SL_C, SL_D_EARLY, NOISE, SL_D_MAIN),
    )
    return AnswerKey(
        program_id="PRG-TST",
        storylines=(
            Storyline(storyline_id="SL-A", name="Storyline A", start_week=1, detection_week=2),
            Storyline(storyline_id="SL-B", name="Storyline B", start_week=1, detection_week=3),
            Storyline(storyline_id="SL-C", name="Storyline C", start_week=1, detection_week=2),
            Storyline(storyline_id="SL-D", name="Storyline D", start_week=3, detection_week=4),
        ),
        weeks=tuple(
            WeeklyAnswerKey(week=index, signals=signals)
            for index, signals in enumerate(lists, start=1)
        ),
        follow_up=FollowUpAnswer(question="Which SKUs?", pareto_sku_ids=("SKU-1",)),
    )


def _produced_weeks() -> Mapping[int, Sequence[Signal]]:
    return {
        1: (),
        2: (_produced(2, "WI-A"), _produced(2, "WI-X", 2)),
        3: (_produced(3, "WI-A"), _produced(3, "WI-C", 2), _produced(3, "WI-D1", 3)),
        4: (_produced(4, "WI-A"), _produced(4, "WI-C", 2), _produced(4, "WI-D1", 3)),
    }


def _outcomes(weeks: range) -> dict[str, tuple[StorylineStatus, int | None, int | None]]:
    card = score_eval(_produced_weeks(), _key(), weeks, THRESHOLDS)
    return {
        outcome.storyline_id: (outcome.status, outcome.first_raised_week, outcome.weeks_early)
        for outcome in card.storylines
    }


def test_storyline_outcomes_over_all_weeks() -> None:
    assert _outcomes(range(1, 5)) == {
        "SL-A": (StorylineStatus.ON_TIME, 2, 0),
        "SL-B": (StorylineStatus.MISSED, None, None),
        "SL-C": (StorylineStatus.LATE, 3, None),
        "SL-D": (StorylineStatus.ON_TIME, 3, 1),
    }


def test_on_time_count_excludes_nothing_over_all_weeks() -> None:
    card = score_eval(_produced_weeks(), _key(), range(1, 5), THRESHOLDS)

    assert (card.on_time_count, card.counted_storylines) == (2, 4)


def test_detection_after_the_last_eval_week_is_not_due_unless_raised_early() -> None:
    assert _outcomes(range(1, 3)) == {
        "SL-A": (StorylineStatus.ON_TIME, 2, 0),
        "SL-B": (StorylineStatus.NOT_DUE, None, None),
        "SL-C": (StorylineStatus.MISSED, None, None),
        "SL-D": (StorylineStatus.NOT_DUE, None, None),
    }
    assert _outcomes(range(1, 4))["SL-D"] == (StorylineStatus.ON_TIME, 3, 1)


def test_not_due_storylines_are_excluded_from_the_on_time_count() -> None:
    card = score_eval(_produced_weeks(), _key(), range(1, 3), THRESHOLDS)

    assert (card.on_time_count, card.counted_storylines) == (1, 2)


def test_detection_before_the_first_eval_week_is_not_covered() -> None:
    outcomes = _outcomes(range(3, 5))

    assert outcomes["SL-A"] == (StorylineStatus.NOT_COVERED, 3, None)
    assert outcomes["SL-C"] == (StorylineStatus.NOT_COVERED, 3, None)
    assert outcomes["SL-B"] == (StorylineStatus.MISSED, None, None)
    assert outcomes["SL-D"] == (StorylineStatus.ON_TIME, 3, 1)


def test_precision_recall_and_counts() -> None:
    card = score_eval(_produced_weeks(), _key(), range(1, 5), THRESHOLDS)

    # Produced: 2 + 3 + 3 = 8, of which 1 + 3 + 3 = 7 match.
    assert (card.produced_count, card.matched_produced_count) == (8, 7)
    # Expected: 0 + 3 + 5 + 6 = 14, of which 0 + 1 + 3 + 3 = 7 are found.
    assert (card.expected_count, card.matched_expected_count) == (14, 7)
    assert card.precision == Decimal("0.875")
    assert card.recall == Decimal("0.5")


def test_false_positives_are_the_unmatched_produced_signals() -> None:
    card = score_eval(_produced_weeks(), _key(), range(1, 5), THRESHOLDS)

    assert [(fp.week, fp.signal.anchors.work_item_ids) for fp in card.false_positives] == [
        (2, ("WI-X",))
    ]


def test_misses_are_the_unmatched_expected_signals_per_week() -> None:
    card = score_eval(_produced_weeks(), _key(), range(1, 5), THRESHOLDS)

    assert [(miss.week, miss.expected.anchors.work_item_ids[0]) for miss in card.misses] == [
        (2, "WI-C"),
        (2, "WI-N"),
        (3, "WI-B"),
        (3, "WI-N"),
        (4, "WI-B"),
        (4, "WI-N"),
        (4, "WI-D2"),
    ]


def test_a_produced_signal_is_compared_only_with_its_own_weeks_key() -> None:
    # WI-C is expected from week 2; a WI-C Signal produced in week 1 has nothing to match.
    produced = {1: (_produced(1, "WI-C"),), 2: ()}

    card = score_eval(produced, _key(), range(1, 3), THRESHOLDS)

    assert card.matched_produced_count == 0
    assert [fp.week for fp in card.false_positives] == [1]


def test_zero_denominators_give_no_rate() -> None:
    card = score_eval({1: ()}, _key(), range(1, 2), THRESHOLDS)

    assert card.produced_count == 0
    assert card.expected_count == 0
    assert card.precision is None
    assert card.recall is None


def test_weeks_without_produced_signals_count_as_empty() -> None:
    card = score_eval({}, _key(), range(2, 3), THRESHOLDS)

    assert (card.produced_count, card.expected_count, card.recall) == (0, 3, Decimal(0))


def test_matching_goes_through_the_one_matcher() -> None:
    with patch.object(evals.scoring, "matches", return_value=False) as matcher:
        card = score_eval(_produced_weeks(), _key(), range(2, 3), THRESHOLDS)

    assert card.matched_produced_count == 0
    assert matcher.call_args.kwargs == {"run_week": 2}


def test_empty_weeks_are_refused() -> None:
    with pytest.raises(ValueError, match="must not be empty"):
        score_eval({}, _key(), range(3, 3), THRESHOLDS)


def test_weeks_outside_the_answer_key_are_refused() -> None:
    with pytest.raises(ValueError, match="week 5 is not in the answer key"):
        score_eval({}, _key(), range(3, 6), THRESHOLDS)


def test_scorecard_keeps_its_weeks_and_thresholds() -> None:
    card = score_eval(_produced_weeks(), _key(), range(2, 4), THRESHOLDS)

    assert (card.first_week, card.last_week) == (2, 3)
    assert card.thresholds == THRESHOLDS
    assert [outcome.name for outcome in card.storylines][:1] == ["Storyline A"]
    assert card.storylines[0].detection_week == 2


# --- data defects ---
#
# A two-week key: week 1 expects nothing; week 2 expects SL-A's Signal (WI-A) and two data
# defects, a Missing Estimate on SCM-594 and Hours on wrong Work Item on SCM-600. Week 2's
# produced Signals: WI-A (a Signal match), a category 7 Signal on SCM-594 (flags the Missing
# Estimate), a category 5 Signal on SCM-594 (not data quality: a false positive) and a
# category 7 Signal on SCM-999 (no defect there: a false positive).

DQ = SignalCategory.DATA_QUALITY


def _defect(work_item_id: str, defect_type: DataDefectType) -> ExpectedDataDefect:
    return ExpectedDataDefect(
        defect_type=defect_type, work_item_ids=(work_item_id,), detection_week=2
    )


MISSING_ESTIMATE = _defect("SCM-594", DataDefectType.MISSING_ESTIMATE)
WRONG_ITEM = _defect("SCM-600", DataDefectType.HOURS_ON_WRONG_WORK_ITEM)


def _defect_key(
    signals: tuple[ExpectedSignal, ...] = (SL_A,),
    defects: tuple[ExpectedDataDefect, ...] = (MISSING_ESTIMATE, WRONG_ITEM),
) -> AnswerKey:
    return AnswerKey(
        program_id="PRG-TST",
        storylines=(
            Storyline(storyline_id="SL-A", name="Storyline A", start_week=1, detection_week=2),
        ),
        weeks=(
            WeeklyAnswerKey(week=1),
            WeeklyAnswerKey(week=2, signals=signals, data_defects=defects),
        ),
        follow_up=FollowUpAnswer(question="Which SKUs?", pareto_sku_ids=("SKU-1",)),
    )


def _defect_produced() -> Mapping[int, Sequence[Signal]]:
    return {
        2: (
            _produced(2, "WI-A"),
            _produced(2, "SCM-594", 2, DQ),
            _produced(2, "SCM-594", 3),
            _produced(2, "SCM-999", 4, DQ),
        )
    }


def test_a_signal_that_flags_a_data_defect_is_not_a_false_positive() -> None:
    card = score_eval(_defect_produced(), _defect_key(), range(1, 3), THRESHOLDS)

    assert [fp.signal.signal_id for fp in card.false_positives] == ["SIG-002-003", "SIG-002-004"]
    assert card.defect_matched_count == 1


def test_defect_matched_signals_leave_the_precision_denominator() -> None:
    card = score_eval(_defect_produced(), _defect_key(), range(1, 3), THRESHOLDS)

    # 4 produced, 1 flags a defect: precision = 1 matched of the other 3.
    assert (card.produced_count, card.matched_produced_count) == (4, 1)
    assert card.precision == Decimal(1) / Decimal(3)
    assert (card.expected_count, card.matched_expected_count, card.recall) == (1, 1, Decimal(1))


def test_data_defects_found_and_missed_are_counted_apart() -> None:
    card = score_eval(_defect_produced(), _defect_key(), range(1, 3), THRESHOLDS)

    assert (card.found_defect_count, card.expected_defect_count) == (1, 2)
    assert [(miss.week, miss.expected.work_item_ids) for miss in card.defect_misses] == [
        (2, ("SCM-600",))
    ]


def test_a_signal_matching_an_expected_signal_stays_a_signal_match() -> None:
    expected = ExpectedSignal(
        category=DQ,
        anchors=SignalAnchors(work_item_ids=("SCM-594",)),
        level=RiskLevel.LOW,
        detection_week=2,
        description="Missing Estimate on SCM-594",
    )
    produced = {2: (_produced(2, "SCM-594", 1, DQ),)}

    card = score_eval(produced, _defect_key(signals=(expected,)), range(1, 3), THRESHOLDS)

    assert (card.matched_produced_count, card.defect_matched_count) == (1, 0)
    assert card.precision == Decimal(1)
    assert card.found_defect_count == 1


def test_without_data_defects_nothing_changes() -> None:
    card = score_eval(_produced_weeks(), _key(), range(1, 5), THRESHOLDS)

    assert (card.defect_matched_count, card.found_defect_count) == (0, 0)
    assert card.expected_defect_count == 0
    assert card.defect_misses == ()
    assert card.precision == Decimal("0.875")


def test_all_produced_signals_flagging_defects_give_no_precision() -> None:
    produced = {2: (_produced(2, "SCM-594", 1, DQ),)}

    card = score_eval(produced, _defect_key(signals=()), range(1, 3), THRESHOLDS)

    assert (card.produced_count, card.defect_matched_count) == (1, 1)
    assert card.precision is None


def test_a_scorecard_written_before_data_defect_scoring_still_loads() -> None:
    card = score_eval(_produced_weeks(), _key(), range(1, 5), THRESHOLDS)
    older = card.model_dump(mode="json")
    for name in (
        "defect_matched_count",
        "expected_defect_count",
        "found_defect_count",
        "defect_misses",
    ):
        del older[name]

    loaded = Scorecard.model_validate(older)

    assert loaded.defect_matched_count == 0
    assert loaded.expected_defect_count == 0
    assert loaded.found_defect_count == 0
    assert loaded.defect_misses == ()
