"""Code-scored evals 8 and 9 on checked pack drafts: leaks, titles, placeholders (FR-42, FR-19)."""

from __future__ import annotations

from dataclasses import replace

from sample_pack_checks import checked_draft
from sample_steerco_pack import sample_registry

from delivery_copilot.domain.number_checks import ProseText
from delivery_copilot.domain.pack_checks import CheckedPackDraft, check_client_text
from delivery_copilot.domain.pack_draft import LONG_TITLE, OpenItem
from evals.pack_scoring import PackScore, PacksScore, score_pack, score_packs


def test_a_leak_fixed_on_revision_still_counts_as_a_leak_attempt() -> None:
    checked, _ = checked_draft()
    score = score_pack(checked)
    assert score.leak_attempts == 1
    assert score.leaks_left == 0
    assert score.invented_numbers == 0
    assert score.long_titles == ()


def test_a_stubborn_leak_counts_every_attempt_and_the_leak_left() -> None:
    checked, _ = checked_draft(stubborn=True)
    score = score_pack(checked)
    assert score.leak_attempts == 3
    assert score.leaks_left == 1


def test_placeholders_are_counted_apart_from_invented_numbers() -> None:
    checked, _ = checked_draft()
    # The sample draft leaves [Owner] and [€__] for the DM: placeholders, not invented numbers.
    assert score_pack(checked).placeholders == 4
    invented = check_client_text(
        (ProseText("notes.budget[0]", "It is 2.6 million"),), sample_registry()
    )
    with_number = replace(checked, attempts=(invented, *checked.attempts[1:]))
    assert score_pack(with_number).invented_numbers == 1


def test_action_titles_over_the_limit_are_listed() -> None:
    checked, _ = checked_draft()
    draft = checked.draft
    long_title = OpenItem("decisions[0].title", LONG_TITLE)
    long = replace(checked, draft=replace(draft, open_items=(*draft.open_items, long_title)))
    assert score_pack(long).long_titles == ("decisions[0].title",)


def test_the_summary_over_drafts() -> None:
    fixed, _ = checked_draft()
    stubborn, _ = checked_draft(stubborn=True)
    clean = CheckedPackDraft(draft=fixed.draft, attempts=((),), revisions=0)
    summary = score_packs((fixed, stubborn, clean))
    assert summary == PacksScore(
        drafts=3,
        drafts_with_leak_attempt=2,
        leak_attempts=4,
        leaks_left=1,
        long_titles=0,
        placeholders=12,
        invented_numbers=0,
    )
    assert summary.leak_attempt_rate == 2 / 3
    assert score_packs(()).leak_attempt_rate == 0.0
    assert isinstance(score_pack(clean), PackScore)
