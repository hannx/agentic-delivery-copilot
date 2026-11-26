"""The eval matcher: the link function plus "produced no later than the run's week" (FR-69)."""

from __future__ import annotations

from unittest.mock import patch

import pytest

import evals.matcher
from delivery_contracts.answer_key import ExpectedSignal, RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.signals import Signal, WorkItemCitation
from evals.matcher import matches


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
