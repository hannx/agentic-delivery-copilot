"""The eval matcher: the link function plus "produced no later than the run's week" (FR-69)."""

from __future__ import annotations

from unittest.mock import patch

import pytest

import evals.matcher
from delivery_contracts.answer_key import (
    DataDefectType,
    ExpectedDataDefect,
    ExpectedSignal,
    RiskLevel,
    SignalAnchors,
    SignalCategory,
)
from delivery_contracts.signals import Signal, WorkItemCitation
from evals.matcher import findings_link, matches, matches_data_defect, matches_finding


def _produced(
    week: int, work_item_id: str = "INT-402", level: RiskLevel = RiskLevel.HIGH
) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-001",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(work_item_ids=(work_item_id,)),
        citations=(WorkItemCitation(work_item_id=work_item_id),),
        week=week,
        level=level,
        description="Interface build slips past its due date",
    )


def _expected(detection_week: int, work_item_id: str = "INT-402") -> ExpectedSignal:
    return ExpectedSignal(
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(work_item_ids=(work_item_id,)),
        level=RiskLevel.HIGH,
        detection_week=detection_week,
        description="Interface build slips past its due date",
    )


def test_linking_signal_produced_in_the_run_week_matches() -> None:
    assert matches(_produced(week=4), _expected(detection_week=4), run_week=4) is True


def test_linking_signal_produced_after_the_run_week_does_not_match() -> None:
    assert matches(_produced(week=5), _expected(detection_week=4), run_week=4) is False


def test_early_detection_matches() -> None:
    assert matches(_produced(week=4), _expected(detection_week=6), run_week=4) is True


def test_non_linking_pair_does_not_match() -> None:
    produced = _produced(week=4, work_item_id="INT-402")
    expected = _expected(detection_week=4, work_item_id="INT-403")

    assert matches(produced, expected, run_week=4) is False


def test_matcher_delegates_the_link_rule_to_the_domain() -> None:
    with patch.object(evals.matcher, "signals_link", return_value=False) as link:
        produced = _produced(week=4)
        expected = _expected(detection_week=4)

        assert matches(produced, expected, run_week=4) is False

    link.assert_called_once_with(produced, expected)


@pytest.mark.parametrize("run_week", [0, -1, True, 2.5, 4.0])
def test_run_week_must_be_a_program_week(run_week: int) -> None:
    with pytest.raises(ValueError, match="run_week"):
        matches(_produced(week=1), _expected(detection_week=1), run_week=run_week)


def test_level_is_not_compared() -> None:
    produced = _produced(week=4, level=RiskLevel.LOW)

    assert matches(produced, _expected(detection_week=4), run_week=4) is True


# --- data defects ---


def _quality(
    week: int,
    *,
    work_item_ids: tuple[str, ...] = (),
    drawdown_ids: tuple[str, ...] = (),
    category: SignalCategory = SignalCategory.DATA_QUALITY,
) -> Signal:
    return Signal(
        signal_id=f"SIG-{week:03d}-001",
        category=category,
        anchors=SignalAnchors(work_item_ids=work_item_ids, drawdown_ids=drawdown_ids),
        citations=(WorkItemCitation(work_item_id="SCM-594"),),
        week=week,
        level=RiskLevel.LOW,
        description="Data quality finding",
    )


def _defect(
    defect_type: DataDefectType = DataDefectType.MISSING_ESTIMATE,
    *,
    work_item_ids: tuple[str, ...] = ("SCM-594",),
    drawdown_ids: tuple[str, ...] = (),
) -> ExpectedDataDefect:
    return ExpectedDataDefect(
        defect_type=defect_type,
        work_item_ids=work_item_ids,
        drawdown_ids=drawdown_ids,
        detection_week=3,
    )


def test_a_data_quality_signal_on_the_defects_work_item_matches_it() -> None:
    produced = _quality(4, work_item_ids=("SCM-594",))
    assert matches_data_defect(produced, _defect(), run_week=4) is True


def test_a_data_quality_signal_on_the_defects_drawdown_matches_it() -> None:
    defect = _defect(
        DataDefectType.UNLINKED_CONTINGENCY_DRAWDOWN, work_item_ids=(), drawdown_ids=("CD-7",)
    )
    assert matches_data_defect(_quality(4, drawdown_ids=("CD-7",)), defect, run_week=4) is True


def test_another_category_on_the_defects_work_item_does_not_match() -> None:
    produced = _quality(4, work_item_ids=("SCM-594",), category=SignalCategory.RISK_AND_STATUS)
    assert matches_data_defect(produced, _defect(), run_week=4) is False


def test_a_data_quality_signal_on_another_work_item_does_not_match() -> None:
    produced = _quality(4, work_item_ids=("SCM-595",))
    assert matches_data_defect(produced, _defect(), run_week=4) is False


def test_a_data_quality_signal_after_the_run_week_does_not_match_a_defect() -> None:
    produced = _quality(5, work_item_ids=("SCM-594",))
    assert matches_data_defect(produced, _defect(), run_week=4) is False


def test_defect_matching_delegates_the_link_rule_to_the_domain() -> None:
    with patch.object(evals.matcher, "signals_link", return_value=False) as link:
        produced = _quality(4, work_item_ids=("SCM-594",))
        assert matches_data_defect(produced, _defect(), run_week=4) is False

    [(first, second), _] = link.call_args
    assert first is produced
    assert second.category is SignalCategory.DATA_QUALITY
    assert second.anchors == SignalAnchors(work_item_ids=("SCM-594",))


def test_defect_matching_checks_the_run_week() -> None:
    with pytest.raises(ValueError, match="run_week"):
        matches_data_defect(_quality(1, work_item_ids=("SCM-594",)), _defect(), run_week=0)


def test_a_finding_given_as_category_and_anchors_matches_a_linking_signal() -> None:
    anchors = SignalAnchors(work_item_ids=("INT-402",), milestone_ids=("MS-05",))
    assert matches_finding(_produced(week=4), SignalCategory.RISK_AND_STATUS, anchors, run_week=4)


def test_a_finding_of_another_category_or_a_later_signal_does_not_match() -> None:
    anchors = SignalAnchors(work_item_ids=("INT-402",))
    assert not matches_finding(_produced(week=4), SignalCategory.LOCAL_BURN, anchors, run_week=4)
    assert not matches_finding(
        _produced(week=5), SignalCategory.RISK_AND_STATUS, anchors, run_week=4
    )


def test_a_finding_refuses_a_run_week_that_is_not_a_program_week() -> None:
    anchors = SignalAnchors(work_item_ids=("INT-402",))
    with pytest.raises(ValueError, match="run_week"):
        matches_finding(_produced(week=4), SignalCategory.RISK_AND_STATUS, anchors, run_week=0)


def test_two_findings_link_through_the_link_function() -> None:
    same = SignalAnchors(dependency_ids=("DEP-01",), work_item_ids=("INT-819",))
    other = SignalAnchors(dependency_ids=("DEP-02",))
    category = SignalCategory.RISK_AND_STATUS
    assert findings_link(category, same, _expected(4, "INT-819"))
    assert not findings_link(category, other, _expected(4, "INT-819"))
