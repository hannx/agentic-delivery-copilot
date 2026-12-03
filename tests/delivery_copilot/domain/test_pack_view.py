"""Tests for the SteerCo Pack render view: values, RAG Statuses, footers, Citations (FR-18-20)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, date, datetime

import pytest
from sample_pack import sample_pack, sample_registry, sample_review

from delivery_copilot.domain.errors import (
    InvalidPackRagError,
    PackTextTooLongError,
    UnknownPackFactError,
    UnknownPackSubjectError,
)
from delivery_copilot.domain.override_commands import OverrideKind
from delivery_copilot.domain.overrides import Override, OverrideDirection, effective_state
from delivery_copilot.domain.pack import (
    ActionRow,
    PackText,
    PackVariant,
    RiskRow,
    SlideKind,
    SteerCoPack,
)
from delivery_copilot.domain.pack_fit import BODY_UNITS, ROW_UNITS, row_units
from delivery_copilot.domain.pack_layouts import (
    CoverLayout,
    EmptyLayout,
    ListLayout,
    OptionsLayout,
    PackView,
    RagMark,
    SlideView,
    StatusLayout,
    TableLayout,
)
from delivery_copilot.domain.pack_view import ROWS_PER_TABLE_SLIDE, build_pack_view

FOOTER = "Source: Weekly Run, week 10 | As of 13 Mar 2026"


def _view(pack: SteerCoPack | None = None, variant: PackVariant = PackVariant.REVIEW) -> PackView:
    return build_pack_view(
        pack or sample_pack(), sample_registry(), effective_state(sample_review()), variant
    )


def _slide(view: PackView, kind: SlideKind) -> SlideView:
    return next(slide for slide in view.slides if slide.kind is kind)


def test_slides_are_numbered_and_every_slide_but_the_cover_has_the_footer() -> None:
    view = _view()
    assert [slide.page for slide in view.slides] == list(range(1, 15))
    assert view.slides[0].footer is None
    assert {slide.footer for slide in view.slides[1:]} == {FOOTER}


def test_cover_shows_program_meeting_and_date() -> None:
    cover = _view().slides[0]
    assert isinstance(cover.layout, CoverLayout)
    assert cover.layout.title == "Atlas ERP Rollout"
    assert cover.layout.subtitle == "Steering Committee 3"
    assert cover.layout.date_line == "16 Mar 2026"


def test_fact_tokens_become_their_resolved_values() -> None:
    risks = _slide(_view(), SlideKind.RISKS)
    assert risks.title.text == "3 critical dependencies"
    budget = _slide(_view(), SlideKind.BUDGET)
    assert isinstance(budget.layout, TableLayout)
    assert budget.layout.rows[0][1].text.text == "EUR 1,200,000.00"


def test_rag_statuses_come_from_effective_state() -> None:
    summary = _slide(_view(), SlideKind.EXECUTIVE_SUMMARY)
    assert isinstance(summary.layout, StatusLayout)
    assert [card.rag for card in summary.layout.cards] == [
        RagMark.GREEN,
        RagMark.AMBER,
        RagMark.RED,
    ]
    milestones = _slide(_view(), SlideKind.MILESTONES)
    assert isinstance(milestones.layout, TableLayout)
    assert [row[3].rag for row in milestones.layout.rows] == [
        RagMark.GREEN,
        RagMark.AMBER,
        RagMark.CANNOT_ASSESS,
    ]


def test_an_override_changes_the_status_shown() -> None:
    review = sample_review()
    override = Override(
        program_id="PRG-ERP",
        run_id="10-20260313T090000Z",
        week=10,
        kind=OverrideKind.RAG_STATUS,
        target_id="WS-FIN",
        original="Green",
        value="Red",
        reason="Close process not tested",
        recorded_at=datetime(2026, 3, 13, 10, tzinfo=UTC),
        direction=OverrideDirection.HARDENING,
    )
    effective = effective_state(review.__class__(items=review.items, overrides=(override,)))
    view = build_pack_view(sample_pack(), sample_registry(), effective, PackVariant.REVIEW)
    summary = _slide(view, SlideKind.EXECUTIVE_SUMMARY)
    assert isinstance(summary.layout, StatusLayout)
    assert summary.layout.cards[0].rag is RagMark.RED


def test_review_variant_shows_citations_next_to_claims() -> None:
    summary = _slide(_view(), SlideKind.EXECUTIVE_SUMMARY)
    assert isinstance(summary.layout, StatusLayout)
    assert summary.layout.cards[2].reason.citations == "Work Item WI-0412"
    assert summary.layout.messages[0].citations == "fact uat_blocked_scenarios.program"


def test_final_variant_shows_no_citation_on_any_slide() -> None:
    view = _view(variant=PackVariant.FINAL)
    texts = [text for slide in view.slides for text in slide.texts()]
    assert texts
    assert all(text.citations == "" for text in texts)
    assert not any("WI-0412" in text.text for text in texts)


def test_decision_detail_lays_options_side_by_side_with_the_recommendation_marked() -> None:
    detail = _slide(_view(), SlideKind.DECISION_DETAIL)
    assert isinstance(detail.layout, OptionsLayout)
    assert detail.title.text == "An extra UAT cycle protects the go-live date at a bounded cost"
    assert [option.recommended for option in detail.layout.options] == [False, True, False]
    assert detail.layout.options[0].risk.text == "12 scenarios still blocked"
    assert detail.layout.deadline == "Decision needed by 20 Mar 2026"


def test_agenda_lists_items_and_decisions_sought() -> None:
    agenda = _slide(_view(), SlideKind.AGENDA)
    assert isinstance(agenda.layout, ListLayout)
    assert [column.heading for column in agenda.layout.columns] == ["Agenda", "Decisions sought"]


def test_read_back_slide_has_its_title_only() -> None:
    read_back = _slide(_view(), SlideKind.READ_BACK)
    assert isinstance(read_back.layout, EmptyLayout)
    assert read_back.title.text == "Read-back: decisions and actions agreed today"


def test_a_long_table_continues_on_a_numbered_continuation_slide() -> None:
    pack = sample_pack()
    rows = tuple(
        RiskRow(
            risk=PackText(text=f"Risk {n}"),
            owner="[Owner]",
            rating="Low",
            ask=PackText(text="For awareness"),
        )
        for n in range(ROWS_PER_TABLE_SLIDE + 2)
    )
    view = _view(pack.model_copy(update={"risks": pack.risks.model_copy(update={"rows": rows})}))
    risk_slides = [slide for slide in view.slides if slide.kind is SlideKind.RISKS]
    assert len(risk_slides) == 2
    assert risk_slides[1].title.text == "3 critical dependencies (cont.)"
    assert [
        len(slide.layout.rows) for slide in risk_slides if isinstance(slide.layout, TableLayout)
    ] == [
        ROWS_PER_TABLE_SLIDE,
        2,
    ]
    assert [slide.page for slide in view.slides] == list(range(1, 16))


def test_an_unknown_fact_is_refused_with_the_slide_named() -> None:
    pack = sample_pack()
    title = PackText(text="[[fact:contract_value.missing]] left")
    bad = pack.model_copy(update={"budget": pack.budget.model_copy(update={"title": title})})
    with pytest.raises(UnknownPackFactError, match=r"contract_value\.missing.*budget"):
        _view(bad)


def test_an_unknown_rag_subject_is_refused() -> None:
    pack = sample_pack()
    card = pack.executive_summary.cards[0].model_copy(update={"subject_id": "WS-NONE"})
    summary = pack.executive_summary.model_copy(update={"cards": (card,)})
    with pytest.raises(UnknownPackSubjectError, match="WS-NONE"):
        _view(pack.model_copy(update={"executive_summary": summary}))


def _long(words: int) -> str:
    return " ".join(["word"] * words)


def test_a_fact_token_in_a_plain_field_is_refused() -> None:
    pack = sample_pack()
    row = pack.risks.rows[0].model_copy(update={"owner": "[[fact:contract_value.program]]"})
    bad = pack.model_copy(update={"risks": pack.risks.model_copy(update={"rows": (row,)})})
    with pytest.raises(UnknownPackFactError, match="risks"):
        _view(bad)


def test_a_malformed_fact_token_is_refused() -> None:
    pack = sample_pack()
    title = PackText(text="Value [[fact:contract_value.program] left")
    bad = pack.model_copy(update={"budget": pack.budget.model_copy(update={"title": title})})
    with pytest.raises(UnknownPackFactError, match="malformed"):
        _view(bad)


def test_an_effective_rag_value_that_is_no_rag_status_is_refused() -> None:
    review = sample_review()
    item = review.items[0]
    override = Override(
        program_id="PRG-ERP",
        run_id="10-20260313T090000Z",
        week=10,
        kind=OverrideKind.RAG_STATUS,
        target_id=item.target_id,
        original=item.original,
        value="Blue",
        reason="Typo",
        recorded_at=datetime(2026, 3, 13, 10, tzinfo=UTC),
        direction=OverrideDirection.NOT_COMPARABLE,
    )
    effective = effective_state(review.__class__(items=review.items, overrides=(override,)))
    with pytest.raises(InvalidPackRagError, match="Blue"):
        build_pack_view(sample_pack(), sample_registry(), effective, PackVariant.REVIEW)


def test_final_deck_shows_a_cr_candidate_as_proposed_not_by_its_signal_id() -> None:
    def ids(variant: PackVariant) -> list[str]:
        slide = _slide(_view(variant=variant), SlideKind.CHANGE_REQUESTS)
        assert isinstance(slide.layout, TableLayout)
        return [row[0].text.text for row in slide.layout.rows]

    assert ids(PackVariant.REVIEW) == ["CR-02", "SIG-010-004"]
    assert ids(PackVariant.FINAL) == ["CR-02", "Proposed"]


def test_decisions_sought_come_from_the_decisions() -> None:
    agenda = _slide(_view(), SlideKind.AGENDA)
    assert isinstance(agenda.layout, ListLayout)
    assert [item.text for item in agenda.layout.columns[1].items] == [
        "Approve an extra UAT cycle before go-live?",
        "Name a business owner for master data cleansing?",
    ]


def test_an_empty_table_says_none_this_period() -> None:
    pack = sample_pack()
    empty = pack.model_copy(update={"benefits": pack.benefits.model_copy(update={"rows": ()})})
    benefits = _slide(_view(empty), SlideKind.BENEFITS)
    assert isinstance(benefits.layout, TableLayout)
    assert [cell.text.text for cell in benefits.layout.rows[0]] == ["None this period", "", "", ""]


def test_wrapping_rows_continue_earlier_than_single_line_rows() -> None:
    pack = sample_pack()
    rows = tuple(
        RiskRow(
            risk=PackText(text=_long(40)),
            owner="[Owner]",
            rating="Low",
            ask=PackText(text="For awareness"),
        )
        for _ in range(ROWS_PER_TABLE_SLIDE)
    )
    view = _view(pack.model_copy(update={"risks": pack.risks.model_copy(update={"rows": rows})}))
    risk_slides = [s for s in view.slides if s.kind is SlideKind.RISKS]
    layouts = [s.layout for s in risk_slides if isinstance(s.layout, TableLayout)]
    assert len(layouts) > 1
    assert all(
        ROW_UNITS + sum(row_units(n) for n in layout.row_lines) <= BODY_UNITS for layout in layouts
    )
    assert all(lines > 1 for layout in layouts for lines in layout.row_lines)


def test_actions_show_done_overdue_and_open_with_the_next_period_list() -> None:
    pack = sample_pack()
    previous = (
        *pack.actions.previous,
        ActionRow(action="Confirm data owner", owner="[Owner]", due=date(2026, 3, 6)),
        ActionRow(action="Book UAT rooms", owner="[Owner]", due=date(2026, 3, 27)),
    )
    view = _view(
        pack.model_copy(update={"actions": pack.actions.model_copy(update={"previous": previous})})
    )
    actions = _slide(view, SlideKind.ACTIONS)
    assert actions.page == 3
    assert isinstance(actions.layout, TableLayout)
    assert [row[3].text.text for row in actions.layout.rows] == ["Done", "Overdue", "Open"]
    assert actions.layout.list_heading == "Next period"
    assert actions.layout.list_items[0].text == ("Start the extra UAT cycle if D1 is approved")


def test_a_next_period_list_that_does_not_fit_under_the_table_gets_its_own_slide() -> None:
    pack = sample_pack()
    previous = tuple(
        ActionRow(action=f"Action {n}", owner="[Owner]", due=date(2026, 3, 6), done=True)
        for n in range(ROWS_PER_TABLE_SLIDE)
    )
    items = tuple(PackText(text=f"Next step {n}") for n in range(8))
    actions = pack.actions.model_copy(update={"previous": previous, "next_period": items})
    slides = [
        s
        for s in _view(pack.model_copy(update={"actions": actions})).slides
        if s.kind is SlideKind.ACTIONS
    ]
    assert len(slides) == 2
    assert isinstance(slides[0].layout, TableLayout)
    assert slides[0].layout.list_items == ()
    assert isinstance(slides[1].layout, ListLayout)
    assert slides[1].layout.columns[0].heading == "Next period"
    assert slides[1].title.text.endswith("(cont.)")


def test_a_long_list_continues_on_a_continuation_slide() -> None:
    pack = sample_pack()
    items = tuple(PackText(text=_long(30)) for _ in range(12))
    appendix = pack.appendix.model_copy(update={"items": items})
    slides = [
        s
        for s in _view(pack.model_copy(update={"appendix": appendix})).slides
        if s.kind is SlideKind.APPENDIX
    ]
    assert len(slides) > 1
    assert slides[-1].title.text.endswith("(cont.)")
    shown = [
        item
        for s in slides
        if isinstance(s.layout, ListLayout)
        for item in s.layout.columns[0].items
    ]
    assert len(shown) == 12


@pytest.mark.parametrize(
    ("change", "where"),
    [
        (
            lambda p: p.model_copy(
                update={"budget": p.budget.model_copy(update={"title": PackText(text=_long(40))})}
            ),
            "title",
        ),
        (lambda p: p.model_copy(update={"source": _long(60)}), "footer"),
    ],
    ids=["title", "footer"],
)
def test_text_that_cannot_continue_and_is_too_long_is_refused(
    change: Callable[[SteerCoPack], SteerCoPack], where: str
) -> None:
    with pytest.raises(PackTextTooLongError, match=where):
        _view(change(sample_pack()))


def test_too_long_card_reason_and_option_field_are_refused() -> None:
    pack = sample_pack()
    card = pack.executive_summary.cards[0].model_copy(update={"reason": PackText(text=_long(60))})
    summary = pack.executive_summary.model_copy(
        update={"cards": (card, *pack.executive_summary.cards[1:])}
    )
    with pytest.raises(PackTextTooLongError, match="executive_summary"):
        _view(pack.model_copy(update={"executive_summary": summary}))
    decision = pack.decisions.decisions[0]
    option = decision.options[0].model_copy(update={"risk": PackText(text=_long(80))})
    long_decision = decision.model_copy(update={"options": (option, *decision.options[1:])})
    decisions = pack.decisions.model_copy(update={"decisions": (long_decision,)})
    with pytest.raises(PackTextTooLongError, match="decision_detail"):
        _view(pack.model_copy(update={"decisions": decisions}))


def test_without_change_requests_page_numbers_stay_continuous() -> None:
    pack = sample_pack()
    empty = pack.model_copy(
        update={"change_requests": pack.change_requests.model_copy(update={"rows": ()})}
    )
    assert [slide.page for slide in _view(empty).slides] == list(range(1, 14))
