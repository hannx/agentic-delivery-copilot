"""CR Candidate recall per source type and data defects per type (FR-49, SM-6).

Each item counts once however many eval weeks list it: a CR Candidate is its source type and
anchors, a data defect its type and IDs. An item is expected when a week that ran lists it,
and found when the run of any such week produced it: a CR Candidate of the same source type
whose Signal links the expected anchors, or a Signal flagging the defect (the eval matcher).
CR Candidates come only from the Scope Analyst, so a code-only run does not assess them; nor
does it assess hours on the wrong open Work Item, which only the Finance Analyst proposes (PRD
FR-11, Story 3.6).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from enum import StrEnum
from typing import Final

from delivery_contracts.answer_key import (
    CRSourceType,
    DataDefectType,
    ExpectedCRCandidate,
    ExpectedDataDefect,
    SignalAnchors,
    SignalCategory,
    WeeklyAnswerKey,
)
from delivery_contracts.base import ContractModel
from evals.matcher import matches_data_defect, matches_finding
from evals.runner import EvalRun

ANALYST_DEFECT_TYPES: Final = frozenset({DataDefectType.HOURS_ON_WRONG_WORK_ITEM})
"""Defect types code has no rule for: an analyst proposes them, so code-only cannot assess them."""


class TypeRecall(ContractModel):
    """Distinct expected items of one type and how many were found."""

    type: str
    expected: int
    found: int | None
    """None when the run could not assess the type (a code-only run for CR Candidates)."""
    not_found: tuple[str, ...] = ()
    """The anchors or IDs of each item not found."""


def anchor_text(anchors: SignalAnchors) -> str:
    """Every anchor ID of ``anchors``, in field order, comma-separated."""
    return ", ".join(
        anchor for name in SignalAnchors.model_fields for anchor in getattr(anchors, name)
    )


def _recall[T: StrEnum, I](  # noqa: PLR0913  # the item accessors of one recall
    types: Iterable[T],
    listed: Mapping[I, list[int]],
    type_of: Callable[[I], T],
    found: Callable[[I, int], bool] | None,
    text: Callable[[I], str],
    *,
    not_assessed: frozenset[T] = frozenset(),
) -> tuple[TypeRecall, ...]:
    recalls: list[TypeRecall] = []
    for kind in types:
        items = [item for item in listed if type_of(item) is kind]
        if not items:
            continue
        if found is None or kind in not_assessed:
            recalls.append(TypeRecall(type=kind.value, expected=len(items), found=None))
            continue
        missing = [i for i in items if not any(found(i, week) for week in listed[i])]
        recalls.append(
            TypeRecall(
                type=kind.value,
                expected=len(items),
                found=len(items) - len(missing),
                not_found=tuple(text(item) for item in missing),
            )
        )
    return tuple(recalls)


def _listed[I](
    runs: Mapping[int, EvalRun],
    keys: Mapping[int, WeeklyAnswerKey],
    items: Callable[[WeeklyAnswerKey], Iterable[I]],
) -> dict[I, list[int]]:
    listed: dict[I, list[int]] = {}
    for week in sorted(runs):
        if week in keys:
            for item in items(keys[week]):
                listed.setdefault(item, []).append(week)
    return listed


def _cr_id(item: ExpectedCRCandidate) -> tuple[CRSourceType, SignalAnchors]:
    return (item.source_type, item.anchors)


def cr_recall(
    runs: Mapping[int, EvalRun], keys: Mapping[int, WeeklyAnswerKey], *, code_only: bool
) -> tuple[TypeRecall, ...]:
    """CR Candidates found per source type, each distinct one counted once."""
    listed = _listed(runs, keys, lambda key: (_cr_id(item) for item in key.cr_candidates))

    def found(item: tuple[CRSourceType, SignalAnchors], week: int) -> bool:
        source_type, anchors = item
        outputs = runs[week].outputs
        candidates = () if outputs is None else outputs.cr_candidates
        return any(
            c.source_type is source_type
            and matches_finding(c.signal, SignalCategory.HIDDEN_SCOPE_CREEP, anchors, run_week=week)
            for c in candidates
        )

    return _recall(
        CRSourceType,
        listed,
        lambda item: item[0],
        None if code_only else found,
        lambda item: anchor_text(item[1]),
    )


def defect_recall(
    runs: Mapping[int, EvalRun], keys: Mapping[int, WeeklyAnswerKey], *, code_only: bool = False
) -> tuple[TypeRecall, ...]:
    """Data defects found per type, each distinct one counted once.

    In a code-only run the types only an analyst proposes are not assessed.
    """
    listed = _listed(runs, keys, lambda key: key.data_defects)

    def found(item: ExpectedDataDefect, week: int) -> bool:
        return any(matches_data_defect(s, item, run_week=week) for s in runs[week].signals)

    return _recall(
        DataDefectType,
        listed,
        lambda item: item.defect_type,
        found,
        lambda item: ", ".join((*item.work_item_ids, *item.drawdown_ids)),
        not_assessed=ANALYST_DEFECT_TYPES if code_only else frozenset(),
    )
