"""Signal identity: the one link function (owner decision D2) and code-assigned Signal IDs.

The Analysts, the Run Report and the eval all decide "same Signal?" with ``signals_link``,
so they cannot disagree (FR-11, FR-69, AD-6).
"""

from __future__ import annotations

from typing import Final, Protocol

from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.signals import Signal, SignalProposal

SPECIFIC_ANCHOR_FIELDS: Final = (
    "work_item_ids",
    "milestone_ids",
    "assumption_ids",
    "dependency_ids",
    "utterance_ids",
    "drawdown_ids",
)
"""Anchor types precise enough to identify one finding; a Workstream alone is not."""

MIN_ID_PART: Final = 1
MAX_ID_PART: Final = 999
"""Week and ordinal in a Signal ID are written with three digits, so each is 1 to 999."""


class Linkable(Protocol):
    """Anything that has a Signal Category and anchors: a Signal, a proposal, an expected one."""

    @property
    def category(self) -> SignalCategory:
        """The Signal Category."""
        ...

    @property
    def anchors(self) -> SignalAnchors:
        """The source records the finding is anchored to."""
        ...


def _specific_ids(anchors: SignalAnchors) -> set[tuple[str, str]]:
    """Every specific anchor as an (anchor type, ID) pair."""
    return {
        (field, anchor_id)
        for field in SPECIFIC_ANCHOR_FIELDS
        for anchor_id in getattr(anchors, field)
    }


def signals_link(a: Linkable, b: Linkable) -> bool:
    """Whether two findings are the same Signal (owner decision D2).

    They link when they share the Signal Category and either share a specific anchor (Work Item,
    Milestone, Assumption, Dependency, utterance or contingency drawdown) or, when neither has
    any specific anchor, share a Workstream.
    """
    if a.category != b.category:
        return False
    specific_a = _specific_ids(a.anchors)
    specific_b = _specific_ids(b.anchors)
    if specific_a or specific_b:
        return bool(specific_a & specific_b)
    return bool(set(a.anchors.workstream_ids) & set(b.anchors.workstream_ids))


def assign_signal_id(proposal: SignalProposal, *, ordinal: int) -> Signal:
    """Number a proposal as ``SIG-<week>-<ordinal>``, using the proposal's week.

    Given a ``Signal``, its old ``signal_id`` is replaced by the new one.

    Raises:
        ValueError: If the ordinal or the week is outside 1 to 999.
    """
    if not MIN_ID_PART <= ordinal <= MAX_ID_PART:
        msg = f"ordinal must be between {MIN_ID_PART} and {MAX_ID_PART}"
        raise ValueError(msg)
    if proposal.week > MAX_ID_PART:
        msg = f"week must be at most {MAX_ID_PART} to fit a Signal ID"
        raise ValueError(msg)
    signal_id = f"SIG-{proposal.week:03d}-{ordinal:03d}"
    fields = {name: getattr(proposal, name) for name in SignalProposal.model_fields}
    return Signal(**fields, signal_id=signal_id)
