"""Contingency drawdown formulas: links, linked and unlinked totals, reconciliation (FR-15).

Expected values are worked out by hand from the drawdowns below.
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.finance import ContingencyDrawdown
from delivery_copilot.domain.contingency import is_linked, links, split_drawdowns, totals_agree


def _drawdown(drawdown_id: str, amount: str, **link: str) -> ContingencyDrawdown:
    return ContingencyDrawdown(
        drawdown_id=drawdown_id, week=3, amount=Decimal(amount), reason="Some reason", **link
    )


WORK_ITEM = _drawdown("CD-001", "200.00", work_item_id="A-1")
UNLINKED = _drawdown("CD-002", "150.00")
RISK = _drawdown("CD-003", "75.50", risk_id="R-1")
DEPENDENCY = _drawdown("CD-004", "24.50", dependency_id="D-1")


@pytest.mark.parametrize(
    ("drawdown", "expected"),
    [(WORK_ITEM, True), (UNLINKED, False), (RISK, True), (DEPENDENCY, True)],
)
def test_a_drawdown_is_linked_when_it_names_a_work_item_risk_or_dependency(
    drawdown: ContingencyDrawdown, expected: bool
) -> None:
    assert is_linked(drawdown) is expected


def test_links_are_labelled_in_work_item_risk_dependency_order() -> None:
    every = _drawdown("CD-009", "1.00", work_item_id="A-1", risk_id="R-1", dependency_id="D-1")
    assert links(every) == (("Work Item", "A-1"), ("Risk", "R-1"), ("Dependency", "D-1"))
    assert links(RISK) == (("Risk", "R-1"),)
    assert links(UNLINKED) == ()


def test_split_separates_linked_and_unlinked_drawdowns_and_totals_them() -> None:
    split = split_drawdowns((WORK_ITEM, UNLINKED, RISK, DEPENDENCY))
    assert split.linked == (WORK_ITEM, RISK, DEPENDENCY)
    assert split.unlinked == (UNLINKED,)
    assert split.linked_total == Decimal("300.00")
    assert split.unlinked_total == Decimal("150.00")


def test_split_of_no_drawdowns_is_zero_and_zero() -> None:
    split = split_drawdowns(())
    assert (split.linked, split.unlinked) == ((), ())
    assert (split.linked_total, split.unlinked_total) == (Decimal(0), Decimal(0))


def test_totals_agree_only_when_linked_plus_unlinked_is_used() -> None:
    split = split_drawdowns((WORK_ITEM, UNLINKED, RISK, DEPENDENCY))
    assert totals_agree(split, Decimal("450.00")) is True
    assert totals_agree(split, Decimal("450.01")) is False
