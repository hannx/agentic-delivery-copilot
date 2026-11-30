"""Contingency drawdown formulas: what each drawdown is linked to, and the linked split (FR-15).

A drawdown is linked when it names the Work Item, Risk or Dependency that consumed it. The
linked and unlinked totals together must equal contingency used (Story 2.4's figure).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Final

from delivery_contracts.finance import ContingencyDrawdown

ZERO: Final = Decimal(0)
WORK_ITEM_LABEL: Final = "Work Item"
RISK_LABEL: Final = "Risk"
DEPENDENCY_LABEL: Final = "Dependency"


def links(drawdown: ContingencyDrawdown) -> tuple[tuple[str, str], ...]:
    """Return what the drawdown is linked to, as (label, ID) pairs: Work Item, Risk, Dependency."""
    found = (
        (WORK_ITEM_LABEL, drawdown.work_item_id),
        (RISK_LABEL, drawdown.risk_id),
        (DEPENDENCY_LABEL, drawdown.dependency_id),
    )
    return tuple((label, record_id) for label, record_id in found if record_id is not None)


def is_linked(drawdown: ContingencyDrawdown) -> bool:
    """Whether the drawdown names a Work Item, Risk or Dependency."""
    return bool(links(drawdown))


@dataclass(frozen=True)
class DrawdownSplit:
    """The week's drawdowns split into linked and unlinked, in source order."""

    linked: tuple[ContingencyDrawdown, ...]
    unlinked: tuple[ContingencyDrawdown, ...]

    @property
    def linked_total(self) -> Decimal:
        """Total amount of the linked drawdowns."""
        return sum((drawdown.amount for drawdown in self.linked), ZERO)

    @property
    def unlinked_total(self) -> Decimal:
        """Total amount of the unlinked drawdowns."""
        return sum((drawdown.amount for drawdown in self.unlinked), ZERO)


def split_drawdowns(drawdowns: Iterable[ContingencyDrawdown]) -> DrawdownSplit:
    """Split drawdowns into linked and unlinked ones."""
    every = tuple(drawdowns)
    return DrawdownSplit(
        linked=tuple(drawdown for drawdown in every if is_linked(drawdown)),
        unlinked=tuple(drawdown for drawdown in every if not is_linked(drawdown)),
    )


def totals_agree(split: DrawdownSplit, used: Decimal) -> bool:
    """Whether linked plus unlinked equals contingency used."""
    return split.linked_total + split.unlinked_total == used
