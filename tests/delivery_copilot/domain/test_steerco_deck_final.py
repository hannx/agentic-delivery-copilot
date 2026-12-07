"""The final pack and the send copy, built from the review deck (FR-20)."""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date

from sample_pack_draft import sample_draft
from sample_steerco_pack import CONTEXT, sample_claims, sample_registry, sample_state

from delivery_copilot.domain.steerco_deck import build_deck
from delivery_copilot.domain.steerco_deck_final import (
    SOURCES,
    final_deck,
    pre_read_file_name,
    send_copy,
)
from delivery_copilot.domain.steerco_deck_view import (
    Paragraph,
    RagChip,
    RunKind,
    SlideKind,
    SlideView,
    SteercoDeck,
    TextRun,
)

DRAFT = sample_draft()
REVIEW = build_deck(
    DRAFT.pack, sample_registry(), sample_state(), sample_claims(), CONTEXT, DRAFT.notes
)
INTERNAL = re.compile(r"WI-\d+|SPK-\d+|TR-\d|SIG-\d|Copilot:|Unverified")


def _runs(slide: SlideView) -> list[TextRun]:
    cells = [] if slide.table is None else [cell for row in slide.table.rows for cell in row]
    boxed = () if slide.box is None else slide.box.paragraphs
    runs = [*slide.title]
    for part in (*slide.body, *cells, *boxed):
        runs += part.runs if isinstance(part, Paragraph) else part.notes
    return runs


def _slide(deck: SteercoDeck, kind: SlideKind) -> SlideView:
    return next(slide for slide in deck.slides if slide.kind is kind)


def test_the_review_deck_carries_the_presenting_notes_of_each_slide() -> None:
    assert _slide(REVIEW, SlideKind.EXECUTIVE_SUMMARY).notes == (
        "Lead with the slip and say that go-live still holds.",
        "Point to the vendor as the one thing to watch.",
    )
    details = [s.notes[0] for s in REVIEW.slides if s.kind is SlideKind.DECISION_DETAIL]
    assert details[1] == "Ask for a priced Change Request before any build starts."
    without = {s.kind for s in REVIEW.slides if not s.notes}
    assert without == {SlideKind.READ_BACK, SlideKind.DIVIDER}


def test_no_review_text_or_internal_id_is_on_a_final_slide() -> None:
    final = final_deck(REVIEW)
    runs = [run for slide in final.slides for run in _runs(slide)]
    assert {run.kind for run in runs} <= {RunKind.TEXT, RunKind.PLACEHOLDER}
    assert not INTERNAL.search("\n".join(run.text for run in runs))
    assert _slide(final, SlideKind.COVER).tag is None
    assert [slide.kind for slide in final.slides] == [slide.kind for slide in REVIEW.slides]


def test_every_citation_removed_from_a_slide_is_in_its_notes_beside_its_text() -> None:
    for review, final in zip(REVIEW.slides, final_deck(REVIEW).slides, strict=True):
        assert final.notes[: len(review.notes)] == review.notes
        for run in _runs(review):
            if run.kind is RunKind.CITATION:
                assert run.text.strip() in "\n".join(final.notes)
    notes = _slide(final_deck(REVIEW), SlideKind.EXECUTIVE_SUMMARY).notes
    assert notes[2] == SOURCES
    assert notes[3] == (
        "- The second data migration rehearsal slipped by 1.5000 weeks "
        "[WI-142; TR-07-3-U06 \N{MIDDLE DOT} SPK-01]"
    )


def test_signal_ids_become_short_labels_with_the_real_id_in_the_notes() -> None:
    final = final_deck(REVIEW)
    risks, changes = _slide(final, SlideKind.RISKS), _slide(final, SlideKind.CHANGE_REQUESTS)
    assert risks.table is not None
    assert changes.table is not None
    assert [_text(row[0]) for row in risks.table.rows] == ["R1"]
    assert [_text(row[0]) for row in changes.table.rows] == ["C1", "CR-007"]
    assert "- R1 is SIG-004-001" in risks.notes
    assert "- C1 is SIG-005-002" in changes.notes


def _text(cell: Paragraph | RagChip) -> str:
    return cell.text if isinstance(cell, Paragraph) else cell.label


def test_the_send_copy_keeps_the_final_slides_and_the_presenting_sentences_only() -> None:
    final, copy = final_deck(REVIEW), send_copy(REVIEW)
    assert [slide.notes for slide in copy.slides] == [slide.notes for slide in REVIEW.slides]
    assert [(s.title, s.body, s.table, s.box) for s in copy.slides] == [
        (s.title, s.body, s.table, s.box) for s in final.slides
    ]


def test_a_fact_token_in_a_name_or_an_owner_shows_its_value() -> None:
    value = "[[fact:contract_value.total]]"
    pack = DRAFT.pack
    decision = pack.decisions[0]
    named = decision.options[0].model_copy(update={"name": value})
    tokens = pack.model_copy(
        update={
            "decisions": (
                decision.model_copy(
                    update={"owner": value, "options": (named, *decision.options[1:])}
                ),
            ),
            "milestones": pack.milestones.model_copy(
                update={"rows": (pack.milestones.rows[0].model_copy(update={"name": value}),)}
            ),
            "budget": pack.budget.model_copy(
                update={"rows": (pack.budget.rows[0].model_copy(update={"line": value}),)}
            ),
            "risks": pack.risks.model_copy(
                update={"rows": (pack.risks.rows[0].model_copy(update={"owner": value}),)}
            ),
            "previous_actions": (pack.previous_actions[0].model_copy(update={"owner": value}),),
        }
    )
    note = replace(DRAFT.notes[0], sentences=(f"Say {value}.",))
    deck = build_deck(tokens, sample_registry(), sample_state(), sample_claims(), CONTEXT, (note,))
    assert "[[fact:" not in repr(deck)
    assert deck.slides[0].notes == ("Say EUR 2,400,000.00.",)


def test_the_send_copys_footer_names_no_run() -> None:
    sources = {s.footer.source for s in send_copy(REVIEW).slides if s.footer is not None}
    assert sources == {"Source: Program data as of 27 Nov 2026"}
    assert CONTEXT.run_id in repr(final_deck(REVIEW))
    assert CONTEXT.run_id not in repr(send_copy(REVIEW))


def test_the_cover_marking_stays_on_the_final_pack_and_the_send_copy() -> None:
    marking = "Confidential \N{MIDDLE DOT} Pre-read"
    assert _slide(REVIEW, SlideKind.COVER).marking == marking
    for deck in (final_deck(REVIEW), send_copy(REVIEW)):
        assert _slide(deck, SlideKind.COVER).marking == marking


def test_the_pre_read_file_is_named_by_program_id_and_meeting_date() -> None:
    name = pre_read_file_name("PRG-ERP", date(2026, 12, 2))
    assert name == "PRG-ERP_SteerCo_2026-12-02_pre-read.pptx"
