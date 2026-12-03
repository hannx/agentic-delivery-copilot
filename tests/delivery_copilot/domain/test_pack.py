"""Tests for the SteerCo Pack model and its slide order (FR-18)."""

from __future__ import annotations

from datetime import date

import pytest
from pydantic import ValidationError
from sample_pack import sample_pack

from delivery_copilot.domain.pack import (
    ActionRow,
    ChangeRequestRow,
    Decision,
    DecisionOption,
    ExecutiveSummarySlide,
    PackText,
    SlideKind,
    SlideRef,
    SteerCoPack,
    pack_slide_order,
)

AS_OF = date(2026, 3, 13)


def _option(name: str, *, recommended: bool = False) -> DecisionOption:
    text = PackText(text=name)
    return DecisionOption(name=name, cost=text, timeline=text, risk=text, recommended=recommended)


def _with(pack: SteerCoPack, **changes: object) -> SteerCoPack:
    return pack.model_copy(update=changes)


def test_full_pack_follows_the_fr18_order_with_one_detail_per_decision() -> None:
    pack = sample_pack()
    assert len(pack.decisions.decisions) == 2
    assert pack_slide_order(pack) == (
        SlideRef(SlideKind.COVER),
        SlideRef(SlideKind.AGENDA),
        SlideRef(SlideKind.EXECUTIVE_SUMMARY),
        SlideRef(SlideKind.DECISIONS),
        SlideRef(SlideKind.DECISION_DETAIL, 0),
        SlideRef(SlideKind.DECISION_DETAIL, 1),
        SlideRef(SlideKind.MILESTONES),
        SlideRef(SlideKind.BUDGET),
        SlideRef(SlideKind.RISKS),
        SlideRef(SlideKind.CHANGE_REQUESTS),
        SlideRef(SlideKind.BENEFITS),
        SlideRef(SlideKind.ACTIONS),
        SlideRef(SlideKind.READ_BACK),
        SlideRef(SlideKind.APPENDIX),
    )


def test_change_requests_slide_is_dropped_when_there_are_none() -> None:
    pack = sample_pack()
    empty = _with(pack, change_requests=pack.change_requests.model_copy(update={"rows": ()}))
    kinds = [ref.kind for ref in pack_slide_order(empty)]
    assert SlideKind.CHANGE_REQUESTS not in kinds
    assert len(kinds) == 13


def test_overdue_previous_action_moves_actions_right_after_the_agenda() -> None:
    pack = sample_pack()
    overdue = ActionRow(action="Confirm test data owner", owner="[Owner]", due=date(2026, 3, 6))
    actions = pack.actions.model_copy(update={"previous": (*pack.actions.previous, overdue)})
    kinds = [ref.kind for ref in pack_slide_order(_with(pack, actions=actions))]
    assert kinds[:4] == [
        SlideKind.COVER,
        SlideKind.AGENDA,
        SlideKind.ACTIONS,
        SlideKind.EXECUTIVE_SUMMARY,
    ]
    assert kinds.count(SlideKind.ACTIONS) == 1


@pytest.mark.parametrize(
    ("due", "done"),
    [(date(2026, 3, 6), True), (AS_OF, False), (date(2026, 3, 20), False)],
    ids=["done-in-the-past", "due-on-the-as-of-date", "due-later"],
)
def test_actions_stay_in_place_when_nothing_is_overdue(due: date, done: bool) -> None:
    pack = sample_pack()
    row = ActionRow(action="Share the test plan", owner="[Owner]", due=due, done=done)
    actions = pack.actions.model_copy(update={"previous": (row,)})
    kinds = [ref.kind for ref in pack_slide_order(_with(pack, actions=actions))]
    assert kinds.index(SlideKind.ACTIONS) == kinds.index(SlideKind.BENEFITS) + 1


def test_a_cr_candidate_alone_keeps_the_change_requests_slide() -> None:
    pack = sample_pack()
    candidate = ChangeRequestRow(
        cr_id="SIG-005-002",
        description=PackText(text="Extra interface to the payroll system"),
        impact=PackText(text="[Impact]"),
        status="Candidate",
    )
    only = _with(
        pack, change_requests=pack.change_requests.model_copy(update={"rows": (candidate,)})
    )
    assert SlideRef(SlideKind.CHANGE_REQUESTS) in pack_slide_order(only)


@pytest.mark.parametrize("count", [1, 4])
def test_a_decision_needs_two_or_three_options(count: int) -> None:
    options = tuple(_option(f"Option {n}", recommended=n == 0) for n in range(count))
    with pytest.raises(ValidationError):
        _decision(options)


@pytest.mark.parametrize("recommended", [(), (0, 1)])
def test_a_decision_marks_exactly_one_draft_recommendation(recommended: tuple[int, ...]) -> None:
    options = tuple(_option(f"Option {n}", recommended=n in recommended) for n in range(3))
    with pytest.raises(ValidationError):
        _decision(options)


def _decision(options: tuple[DecisionOption, ...]) -> Decision:
    return Decision(
        decision_id="D1",
        question=PackText(text="Approve the extra test cycle?"),
        detail_title=PackText(text="An extra test cycle protects the go-live date"),
        options=options,
        deadline=date(2026, 3, 20),
        cost_of_delay=PackText(text="[€__] per week"),
        approval=PackText(text="The committee approves option B."),
    )


def test_the_executive_summary_holds_at_most_five_status_cards() -> None:
    card = sample_pack().executive_summary.cards[0]
    with pytest.raises(ValidationError):
        ExecutiveSummarySlide(title=PackText(text="Status"), cards=(card,) * 6)
