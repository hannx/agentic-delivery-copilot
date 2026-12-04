"""Overrides and effective state: the DM's changes to what the copilot proposed (FR-25, G-4).

A run's **Review Items** are what the DM can override, each by a stable ID (AD-16): every
RAG Status shown (Workstream or Milestone ID, after the data gate), every Risk (Risk ID),
every Signal (Signal ID) and every CR Candidate (CR Candidate ID). An **Override** records
the copilot's original, the DM's value, her reason, her role, the time and the direction,
which code computes: RAG rank Green < Amber < Red ("Cannot assess" is not comparable); a
Risk Score (likelihood times impact) below the original range softens, above it hardens,
inside it is unchanged; a false positive softens; an accepted CR Candidate hardens and a
rejected one softens.

Overrides carry forward. A run's carried Overrides are those in effect in its previous
final run: that run's own Overrides plus those it carried, the latest per target winning.
One lapses when its target is not proposed in the new run, when a Signal-based target
(Signal, Risk, CR Candidate) gained an anchor or its Risk Score range changed, or when the
copilot's proposal for a RAG subject changed. :func:`effective_state` is the only place
effective values are decided; every renderer reads it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING, Final, Literal

from pydantic import AwareDatetime

from delivery_contracts.answer_key import RagStatus, SignalAnchors
from delivery_contracts.base import ContractModel, SourceId, Text, Week
from delivery_contracts.program_config import SimpleName
from delivery_contracts.signals import Signal
from delivery_copilot.domain.override_commands import (
    CRDecision,
    FalsePositiveOverride,
    OverrideCommand,
    OverrideKind,
    RagStatusOverride,
    RiskScoreOverride,
)
from delivery_copilot.domain.rag_gate import GatedRag
from delivery_copilot.domain.raid_analyst_view import anchor_pairs, gated_rag_statuses
from delivery_copilot.domain.raid_assessment import RANGE_DASH, score_text
from delivery_copilot.domain.risk import RiskRatingRange
from delivery_copilot.domain.run_signals import run_signals_of
from delivery_copilot.domain.scope_assessment import CRCandidate

if TYPE_CHECKING:
    from delivery_copilot.domain.number_justifications import NumberJustification
    from delivery_copilot.domain.run_report import ReportInputs

DM_ROLE: Final = "Delivery Manager"
RAG_RANK: Final = {RagStatus.GREEN: 0, RagStatus.AMBER: 1, RagStatus.RED: 2}
"""How severe a RAG Status is: Green < Amber < Red."""
FALSE_POSITIVE_TEXT: Final = "False positive"
PROPOSED_TEXT: Final = "Proposed"
DECISION_TEXT: Final = {CRDecision.ACCEPTED: "Accepted", CRDecision.REJECTED: "Rejected"}
SIGNAL_BASED: Final = frozenset(
    {OverrideKind.SIGNAL, OverrideKind.RISK_SCORE, OverrideKind.CR_CANDIDATE}
)
"""Kinds whose target is a Signal: they lapse when it gains an anchor."""


class OverrideDirection(StrEnum):
    """Whether an Override makes the picture softer or harder than the copilot's (SM-C1)."""

    SOFTENING = "softening"
    HARDENING = "hardening"
    UNCHANGED = "unchanged"
    NOT_COMPARABLE = "not_comparable"


class ReviewItem(ContractModel):
    """Something the copilot proposed in a run that the DM can override.

    Attributes:
        kind: What kind of proposal it is.
        target_id: Its stable ID (Workstream or Milestone ID, Risk ID, Signal ID, CR
            Candidate ID).
        label: What it is, for the page.
        original: The copilot's proposal as shown, e.g. ``Green`` or ``12``-``16``.
        rag_rank: The rank of a RAG Status; None for "Cannot assess" and other kinds.
        score_min: The low end of the Risk Score range of a Risk, or of a Signal that is a
            Risk; None otherwise.
        score_max: The high end of a Risk's Risk Score range; None for other kinds.
        anchors: The anchors of a Signal-based item's Signal; None for a RAG Status.
    """

    kind: OverrideKind
    target_id: SourceId
    label: Text
    original: Text
    rag_rank: int | None = None
    score_min: int | None = None
    score_max: int | None = None
    anchors: SignalAnchors | None = None

    @property
    def key(self) -> tuple[OverrideKind, str]:
        """Its kind and target ID: what an Override targets."""
        return (self.kind, self.target_id)


class Override(ContractModel):
    """The DM's change to one Review Item of a run, as recorded (append-only).

    ``likelihood``, ``impact`` and ``score`` are set for a Risk Score Override only.
    """

    program_id: SimpleName
    run_id: SimpleName
    week: Week
    kind: OverrideKind
    target_id: SourceId
    original: Text
    value: Text
    reason: Text
    role: Literal["Delivery Manager"] = DM_ROLE
    recorded_at: AwareDatetime
    direction: OverrideDirection
    likelihood: int | None = None
    impact: int | None = None
    score: int | None = None

    @property
    def key(self) -> tuple[OverrideKind, str]:
        """Its kind and target ID."""
        return (self.kind, self.target_id)


def _compare(new: int, low: int, high: int) -> OverrideDirection:
    if new < low:
        return OverrideDirection.SOFTENING
    if new > high:
        return OverrideDirection.HARDENING
    return OverrideDirection.UNCHANGED


def _rag_change(item: ReviewItem, command: RagStatusOverride) -> dict[str, object]:
    rank = RAG_RANK[command.status]
    direction = (
        OverrideDirection.NOT_COMPARABLE
        if item.rag_rank is None
        else _compare(rank, item.rag_rank, item.rag_rank)
    )
    return {"value": command.status.value, "direction": direction}


def _score_change(item: ReviewItem, command: RiskScoreOverride) -> dict[str, object]:
    score = command.likelihood * command.impact
    if item.score_min is None or item.score_max is None:  # pragma: no cover - a Risk has both
        msg = f"Review Item {item.target_id} has no Risk Score"
        raise ValueError(msg)
    return {
        "value": (
            f"{score} (likelihood {command.likelihood} \N{MULTIPLICATION SIGN} "
            f"impact {command.impact})"
        ),
        "direction": _compare(score, item.score_min, item.score_max),
        "likelihood": command.likelihood,
        "impact": command.impact,
        "score": score,
    }


def _change(item: ReviewItem, command: OverrideCommand) -> dict[str, object]:
    if isinstance(command, RagStatusOverride):
        return _rag_change(item, command)
    if isinstance(command, RiskScoreOverride):
        return _score_change(item, command)
    if isinstance(command, FalsePositiveOverride):
        return {"value": FALSE_POSITIVE_TEXT, "direction": OverrideDirection.SOFTENING}
    hardens = command.decision is CRDecision.ACCEPTED
    return {
        "value": DECISION_TEXT[command.decision],
        "direction": OverrideDirection.HARDENING if hardens else OverrideDirection.SOFTENING,
    }


def make_override(
    command: OverrideCommand,
    item: ReviewItem,
    *,
    program_id: str,
    week: int,
    recorded_at: datetime,
) -> Override:
    """Return the Override ``command`` records on ``item``, its direction computed by code.

    Raises:
        ValueError: If the command does not target ``item``.
    """
    if (command.override_kind, command.target_id) != item.key:
        msg = (
            f"the {command.override_kind} Override on {command.target_id} "
            f"does not target {item.kind} {item.target_id}"
        )
        raise ValueError(msg)
    return Override.model_validate(
        {
            "program_id": program_id,
            "run_id": command.run_id,
            "week": week,
            "kind": item.kind,
            "target_id": item.target_id,
            "original": item.original,
            "reason": command.reason,
            "recorded_at": recorded_at,
            **_change(item, command),
        }
    )


@dataclass(frozen=True)
class DirectionCounts:
    """How many Overrides soften, harden, leave unchanged or cannot be compared (SM-C1)."""

    softening: int
    hardening: int
    unchanged: int
    not_comparable: int


def direction_counts(overrides: Iterable[Override]) -> DirectionCounts:
    """Count ``overrides`` by direction."""
    directions = [override.direction for override in overrides]
    return DirectionCounts(
        softening=directions.count(OverrideDirection.SOFTENING),
        hardening=directions.count(OverrideDirection.HARDENING),
        unchanged=directions.count(OverrideDirection.UNCHANGED),
        not_comparable=directions.count(OverrideDirection.NOT_COMPARABLE),
    )


# --- Review Items of a run ---


def _unique(items: Iterable[ReviewItem]) -> tuple[ReviewItem, ...]:
    """Each target once, the first kept."""
    kept: dict[tuple[OverrideKind, str], ReviewItem] = {}
    for item in items:
        kept.setdefault(item.key, item)
    return tuple(kept.values())


def rag_review_items(gated: Iterable[GatedRag]) -> tuple[ReviewItem, ...]:
    """One Review Item per RAG Status shown, ranked unless it is "Cannot assess"."""
    statuses = {status.value: status for status in RagStatus}
    return _unique(
        ReviewItem(
            kind=OverrideKind.RAG_STATUS,
            target_id=rag.subject_id,
            label=f"{rag.subject_type.value} {rag.subject_id}",
            original=rag.status,
            rag_rank=RAG_RANK[statuses[rag.status]] if rag.status in statuses else None,
        )
        for rag in gated
    )


def risk_review_item(
    risk_id: str, label: str, rating: RiskRatingRange, anchors: SignalAnchors
) -> ReviewItem:
    """The Review Item of a Risk: its Risk Score range and its Signal's anchors."""
    return ReviewItem(
        kind=OverrideKind.RISK_SCORE,
        target_id=risk_id,
        label=label,
        original=score_text(rating),
        score_min=rating.min_score,
        score_max=rating.max_score,
        anchors=anchors,
    )


def signal_review_item(signal: Signal, rating: RiskRatingRange | None = None) -> ReviewItem:
    """The Review Item of a Signal: raised at its level, with its Risk's Score range if any."""
    return ReviewItem(
        kind=OverrideKind.SIGNAL,
        target_id=signal.signal_id,
        label=signal.description,
        original=f"Raised ({signal.level.value})",
        score_min=None if rating is None else rating.min_score,
        score_max=None if rating is None else rating.max_score,
        anchors=signal.anchors,
    )


def cr_review_item(candidate: CRCandidate, anchors: SignalAnchors) -> ReviewItem:
    """The Review Item of a CR Candidate: proposed, with its Signal's anchors."""
    return ReviewItem(
        kind=OverrideKind.CR_CANDIDATE,
        target_id=candidate.cr_candidate_id,
        label=candidate.reason.text,
        original=PROPOSED_TEXT,
        anchors=anchors,
    )


def review_items(inputs: ReportInputs) -> tuple[ReviewItem, ...]:
    """Every Review Item of a run: RAG Statuses, Risks, Signals, then CR Candidates.

    A Signal-based item takes the anchors of the run's merged Signal with its ID; a Signal
    that is a Risk also takes that Risk's Score range, so an Override on it lapses when the
    range changes.
    """
    run_signals = run_signals_of(inputs)
    merged = {signal.signal_id: signal for signal in run_signals.signals}

    def anchors(signal: Signal) -> SignalAnchors:
        return merged.get(signal.signal_id, signal).anchors

    risks = () if run_signals.risk is None else run_signals.risk.risks
    candidates = () if run_signals.scope is None else run_signals.scope.cr_candidates
    ratings = {risk.risk_id: risk.rating for risk in risks}
    return _unique(
        (
            *rag_review_items(gated_rag_statuses(inputs)),
            *(
                risk_review_item(r.risk_id, r.entry.description.text, r.rating, anchors(r.signal))
                for r in risks
            ),
            *(signal_review_item(s, ratings.get(s.signal_id)) for s in run_signals.signals),
            *(cr_review_item(c, anchors(c.signal)) for c in candidates),
        )
    )


# --- Carry-forward ---


@dataclass(frozen=True)
class LapsedOverride:
    """An Override of an earlier final week that is no longer in effect, and why."""

    override: Override
    why: str


@dataclass(frozen=True)
class ReviewedRun:
    """A final run in the chain of previous final weeks: its Review Items and own Overrides."""

    run_id: str
    week: int
    items: tuple[ReviewItem, ...]
    overrides: tuple[Override, ...]


def _gained(old: SignalAnchors | None, new: SignalAnchors | None) -> tuple[str, ...]:
    before = set(anchor_pairs(old)) if old is not None else set()
    after = () if new is None else anchor_pairs(new)
    return tuple(f"{label} {record}" for label, record in after if (label, record) not in before)


def _range(item: ReviewItem) -> str:
    """The Risk Score range of an item as shown: ``12``, or ``12`` en dash ``16``."""
    if item.score_min == item.score_max:
        return str(item.score_min)
    return f"{item.score_min}{RANGE_DASH}{item.score_max}"


def _lapse(override: Override, old: ReviewItem | None, new: ReviewItem | None) -> str | None:
    """Why ``override`` lapses from the ``old`` proposal to the ``new`` one; None if it stays."""
    if new is None:
        return f"{override.target_id} is not proposed in this run"
    if old is None:
        return None
    if override.kind is OverrideKind.RAG_STATUS and old.original != new.original:
        return f"the copilot's proposal changed from {old.original} to {new.original}"
    if override.kind in SIGNAL_BASED and old.anchors is not None:
        gained = _gained(old.anchors, new.anchors)
        if gained:
            return f"its Signal gained an anchor: {', '.join(gained)}"
    ranged = None not in (old.score_min, old.score_max, new.score_min, new.score_max)
    if (
        override.kind in SIGNAL_BASED
        and ranged
        and (old.score_min, old.score_max) != (new.score_min, new.score_max)
    ):
        return f"its Risk Score changed from {_range(old)} to {_range(new)}"
    return None


def _check(
    overrides: Iterable[Override], old: Sequence[ReviewItem], new: Sequence[ReviewItem]
) -> tuple[tuple[Override, ...], tuple[LapsedOverride, ...]]:
    before = {item.key: item for item in old}
    after = {item.key: item for item in new}
    kept: list[Override] = []
    lapsed: list[LapsedOverride] = []
    for override in overrides:
        why = _lapse(override, before.get(override.key), after.get(override.key))
        if why is None:
            kept.append(override)
        else:
            lapsed.append(LapsedOverride(override=override, why=why))
    return tuple(kept), tuple(lapsed)


def carry_overrides(
    chain: Sequence[ReviewedRun], items: Sequence[ReviewItem]
) -> tuple[tuple[Override, ...], tuple[LapsedOverride, ...]]:
    """Return the Overrides carried into a run, and those that lapse at it.

    Args:
        chain: The previous final runs, oldest first, ending with the run's previous final
            week; empty when there is none.
        items: The run's Review Items.
    """
    in_effect: dict[tuple[OverrideKind, str], Override] = {}
    previous: Sequence[ReviewItem] = ()
    for run in chain:
        kept, _ = _check(in_effect.values(), previous, run.items)
        in_effect = {override.key: override for override in kept}
        for override in run.overrides:
            in_effect.pop(override.key, None)
            in_effect[override.key] = override
        previous = run.items
    return _check(in_effect.values(), previous, items)


# --- Effective state ---


@dataclass(frozen=True)
class RunReview:
    """A run's Review Items and its Overrides: own (in the order recorded), carried, lapsed.

    ``justifications`` are the SteerCo Pack numbers the DM justified (Story 5.7): they change
    no effective value, but the Overrides section shows them.
    """

    items: tuple[ReviewItem, ...]
    overrides: tuple[Override, ...] = ()
    carried: tuple[Override, ...] = ()
    lapsed: tuple[LapsedOverride, ...] = ()
    justifications: tuple[NumberJustification, ...] = ()


@dataclass(frozen=True)
class EffectiveItem:
    """A Review Item with the Override in effect on it, if any."""

    item: ReviewItem
    override: Override | None = None
    carried: bool = False

    @property
    def value(self) -> str:
        """The effective value: the DM's if overridden, else the copilot's proposal."""
        return self.item.original if self.override is None else self.override.value


@dataclass(frozen=True)
class EffectiveState:
    """What is in effect for a run after the DM's review.

    Attributes:
        items: Every Review Item with its effective value, in item order.
        log: The run's own Overrides in the order recorded.
        carried: Overrides carried from the previous final week and still in effect there.
        lapsed: Overrides of earlier final weeks that lapse at this run, and why.
        counts: The directions of the run's own Overrides.
    """

    items: tuple[EffectiveItem, ...]
    log: tuple[Override, ...]
    carried: tuple[Override, ...]
    lapsed: tuple[LapsedOverride, ...]
    counts: DirectionCounts

    @property
    def overridden(self) -> tuple[EffectiveItem, ...]:
        """The Review Items with an Override in effect, in item order."""
        return tuple(entry for entry in self.items if entry.override is not None)


def effective_state(review: RunReview) -> EffectiveState:
    """Apply the carried Overrides, then the run's own in the order recorded; the last wins.

    The order recorded, not the time stamped, decides: a simulated Clock may stamp a later
    Override with an earlier time.
    """
    log = review.overrides
    carried_keys = {override.key for override in review.carried}
    in_effect = {override.key: override for override in (*review.carried, *log)}
    own_keys = {override.key for override in log}
    return EffectiveState(
        items=tuple(
            EffectiveItem(
                item=item,
                override=in_effect.get(item.key),
                carried=item.key in carried_keys and item.key not in own_keys,
            )
            for item in review.items
        ),
        log=log,
        carried=review.carried,
        lapsed=review.lapsed,
        counts=direction_counts(log),
    )
