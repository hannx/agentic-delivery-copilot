"""A pack version's review deck and cover message, rebuilt from its text and the run's state."""

from __future__ import annotations

from sample_pack_draft import sample_cover_message, sample_cover_message_output, sample_draft
from sample_steerco_pack import CONTEXT, sample_records, sample_state

from delivery_copilot.domain.pack_review import PackReviewInputs, cover_text, review_deck
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.steerco_deck_view import RunKind, SteercoDeck

INPUTS = PackReviewInputs(sample_state(), sample_records(), CONTEXT)


def _unverified(deck: SteercoDeck) -> set[str]:
    paragraphs = [p for slide in deck.slides for p in slide.body]
    return {p.text for p in paragraphs if any(r.kind is RunKind.UNVERIFIED for r in p.runs)}


def test_the_review_deck_marks_only_the_claims_that_fail_a_check() -> None:
    draft = sample_draft()
    version = PackVersion.from_draft(draft, 1, sample_cover_message_output())
    assert _unverified(review_deck(version, INPUTS)) == set()
    claims = (draft.pack.appendix.claims[0].model_copy(update={"text": "The margin is thin"}),)
    appendix = draft.pack.appendix.model_copy(update={"claims": claims})
    failing = version.next_version(draft.pack.model_copy(update={"appendix": appendix}), ())
    assert _unverified(review_deck(failing, INPUTS)) == {"The margin is thin [Unverified]"}


def test_the_cover_text_is_the_one_the_cover_message_writer_assembled() -> None:
    draft = sample_draft()
    version = PackVersion.from_draft(draft, 1, sample_cover_message_output())
    assert cover_text(version, INPUTS) == sample_cover_message(draft).text
    assert "[Where we are on plan]" in cover_text(PackVersion.from_draft(draft, 1), INPUTS)
