"""Which slide shows a location of the pack, and which locations no slide shows."""

from __future__ import annotations

from dataclasses import replace

import pytest
from sample_pack_draft import sample_draft
from sample_steerco_pack import CONTEXT, sample_deck, sample_pack, sample_state

from delivery_copilot.domain.pack_slides import PackSlides
from delivery_copilot.domain.steerco_deck_view import SlideKind


def test_each_location_names_the_page_its_slide_has_in_the_deck() -> None:
    pack = sample_pack()
    slides = PackSlides.of(pack, sample_state(), CONTEXT)
    pages = {slide.kind: page for page, slide in enumerate(sample_deck(pack).slides, start=1)}
    second_detail = pages[SlideKind.DECISION_DETAIL]  # the last one wins
    for location, page in {
        "executive_summary.title": pages[SlideKind.EXECUTIVE_SUMMARY],
        "decisions_title": pages[SlideKind.DECISIONS],
        "decisions[0].options[1].cost.text": second_detail - 1,
        "decisions[1].owner": second_detail,
        "notes.decision_detail[1][0]": second_detail,
        "milestones.rows[0].milestone_id": pages[SlideKind.MILESTONES],
        "next_period[0].text": pages[SlideKind.ACTIONS],
        "previous_actions[0].owner": pages[SlideKind.ACTIONS],
        "actions_title": pages[SlideKind.ACTIONS],
        "notes.actions[0]": pages[SlideKind.ACTIONS],
        "change_requests[0].description.text": pages[SlideKind.CHANGE_REQUESTS],
        "appendix.claims[0].text": pages[SlideKind.APPENDIX],
    }.items():
        assert (location, slides.number(location)) == (location, page)
    assert slides.number("cover_message.on_plan") is None
    assert slides.shows("cover_message.on_plan")


def test_a_dismissed_risk_is_on_no_slide() -> None:
    slides = PackSlides.of(sample_pack(), sample_state(), CONTEXT)
    assert slides.shows("risks.rows[0].owner")
    assert not slides.shows("risks.rows[1].owner")  # SIG-005-003 is a false positive


@pytest.mark.parametrize("location", ["change_requests_title", "notes.change_requests[0]"])
def test_a_dropped_slide_shows_nothing(location: str) -> None:
    draft = replace(
        sample_draft(), pack=sample_draft().pack.model_copy(update={"change_requests": ()})
    )
    slides = PackSlides.of(draft.pack, sample_state(), CONTEXT)
    assert not slides.shows(location)
    assert slides.number(location) is None


def test_a_dismissed_cr_candidate_is_on_no_slide() -> None:
    pack = sample_pack()
    dismissed = pack.change_requests[0].model_copy(update={"change_request_id": "SIG-005-003"})
    pack = pack.model_copy(update={"change_requests": (dismissed, pack.change_requests[1])})
    slides = PackSlides.of(pack, sample_state(), CONTEXT)
    assert not slides.shows("change_requests[0].description.text")
    assert slides.shows("change_requests[1].description.text")
