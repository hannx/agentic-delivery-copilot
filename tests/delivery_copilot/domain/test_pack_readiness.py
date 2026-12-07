"""The readiness checks of the SteerCo Pack: every failure, its place and its fix (FR-27)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sample_pack_checks import leak_registry
from sample_pack_draft import ready_version, sample_cover_message_output
from sample_steerco_pack import CONTEXT, PROGRAM_ID, RUN_ID, sample_records, sample_state

from delivery_contracts.steerco_pack import PackClaim, SteercoPack
from delivery_copilot.domain.cover_message import PLACEHOLDER_BULLETS
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_readiness import (
    DECK,
    ReadinessCheck,
    ReadinessFailure,
    check_readiness,
    deck_style_failures,
    pre_read_name_failures,
    readiness_message,
    source_date_failures,
)
from delivery_copilot.domain.pack_review import PackReviewInputs, review_deck
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.steerco_deck_view import Footer, SlideKind, SteercoDeck

INPUTS = PackReviewInputs(
    sample_state(), replace(sample_records(), registry=leak_registry()), CONTEXT
)


READY = ready_version()


def _with(**changes: object) -> PackVersion:
    pack: SteercoPack = READY.pack.model_copy(update=changes)
    return READY.next_version(pack, READY.slide_notes)


def _check(
    version: PackVersion,
    *justified: NumberJustification,
    inputs: PackReviewInputs = INPUTS,
) -> tuple[ReadinessFailure, ...]:
    return check_readiness(version, inputs, justified)


def _kinds(version: PackVersion) -> list[tuple[ReadinessCheck, str, int | None]]:
    return [(f.check, f.location, f.slide) for f in _check(version)]


def test_a_filled_in_pack_is_ready() -> None:
    assert _check(READY) == ()


def test_a_placeholder_a_missing_owner_and_an_unknown_fact_block_with_their_fix() -> None:
    risks = READY.pack.risks
    version = _with(
        risks=risks.model_copy(
            update={
                "title": "The risk is [Name]",
                "rows": (risks.rows[0].model_copy(update={"owner": None}),),
                "so_what": (PackClaim(text="It costs [[fact:contract_value.nope]]"),),
            }
        )
    )
    found = _check(version)
    assert [(f.location, f.detail) for f in found if f.check is ReadinessCheck.PLACEHOLDER] == [
        ("risks.title", "[Name]"),
        ("risks.rows[0].owner", "[Owner]"),
        ("risks.so_what[0].text", "[Missing figure] for fact contract_value.nope"),
    ]
    assert f'copilot edit --run {RUN_ID} "<' in found[0].fix
    assert "risks.title" in found[0].fix


@pytest.mark.parametrize("text", ["A title with [", "A [[fact:contract_value.total title"])
def test_a_stray_bracket_is_a_placeholder_left(text: str) -> None:
    budget = READY.pack.budget.model_copy(update={"title": text})
    assert ReadinessCheck.PLACEHOLDER in {f.check for f in _check(_with(budget=budget))}


def test_a_failed_text_check_is_a_failure_and_a_client_safe_leak_names_no_justification() -> None:
    budget = READY.pack.budget.model_copy(update={"title": "The margin is thin"})
    [failure] = _check(_with(budget=budget))
    assert (failure.check, failure.location) == (ReadinessCheck.TEXT, "budget.title")
    assert "justify" not in failure.fix


def test_an_unknown_id_is_fixed_by_an_edit_to_a_valid_one() -> None:
    row = READY.pack.risks.rows[0].model_copy(update={"risk_id": "SIG-009-009"})
    risks = READY.pack.risks.model_copy(update={"rows": (row,)})
    [failure] = _check(_with(risks=risks))
    assert failure.check is ReadinessCheck.TEXT
    assert failure.fix == (
        f'copilot edit --run {RUN_ID} "<one of SIG-004-001> at risks.rows[0].risk_id"'
    )


def test_evidence_needs_a_citation_or_a_fact_and_a_proposal_does_not() -> None:
    budget = READY.pack.budget
    row = budget.rows[0].model_copy(update={"figure": PackClaim(text="As planned")})
    version = _with(budget=budget.model_copy(update={"rows": (row,)}))
    assert _kinds(version) == [
        (
            ReadinessCheck.UNVERIFIED,
            "budget.rows[0].figure.text",
            INPUTS.slides(version).number("budget"),
        )
    ]
    so_what = budget.model_copy(update={"so_what": (PackClaim(text="As planned"),)})
    assert _kinds(_with(budget=so_what)) == []


def test_text_no_slide_shows_is_skipped() -> None:
    risks = READY.pack.risks
    hidden = risks.rows[0].model_copy(update={"risk_id": "SIG-005-003", "owner": None})
    version = _with(risks=risks.model_copy(update={"rows": (*risks.rows, hidden)}))
    assert _check(version) == ()


def test_an_override_without_a_reason_blocks() -> None:
    state = INPUTS.state
    items = tuple(
        replace(entry, override=entry.override.model_copy(update={"reason": " "}))
        if entry.override is not None and entry.item.target_id == "MS-03"
        else entry
        for entry in state.items
    )
    blank: EffectiveState = replace(state, items=items)
    [failure] = _check(READY, inputs=replace(INPUTS, state=blank))
    assert (failure.check, failure.location) == (ReadinessCheck.OVERRIDE_REASON, "MS-03")
    assert "copilot override rag-status" in failure.fix


@pytest.mark.parametrize(
    "title",
    [
        "One two three four five six seven eight nine ten eleven twelve thirteen fourteen"
        " fifteen sixteen",
        "The plan holds. The budget does too",
        "The plan holds! Nothing to do",
        "It is \N{LEFT DOUBLE QUOTATION MARK}done.\N{RIGHT DOUBLE QUOTATION MARK} Next is testing",
        "The plan holds. 3 steps remain",
        "The plan holds. \N{EURO SIGN}5 remain",
    ],
)
def test_an_action_title_is_one_sentence_of_at_most_15_words(title: str) -> None:
    risks = READY.pack.risks.model_copy(update={"title": title})
    found = [f for f in _check(_with(risks=risks)) if f.check is ReadinessCheck.STYLE]
    assert [f.location for f in found] == ["risks.title"]


@pytest.mark.parametrize(
    "title",
    [
        "Custom build vs. SAP standard",
        "Costs incl. VAT hold, approx. One week, e.g. Testing, i.e. Finance",
        "Milestone no. 3 holds",
    ],
)
def test_an_abbreviation_ends_no_sentence(title: str) -> None:
    risks = READY.pack.risks.model_copy(update={"title": title})
    assert ReadinessCheck.STYLE not in {f.check for f in _check(_with(risks=risks))}


def test_the_notes_of_a_slide_are_at_most_three_sentences() -> None:
    notes = [
        replace(slide, sentences=("One. Two. Three. Four.",)) if slide.slide == "risks" else slide
        for slide in READY.slide_notes
    ]
    [failure] = _check(READY.next_version(READY.pack, notes))
    assert (failure.check, failure.location) == (ReadinessCheck.STYLE, "notes.risks")


def test_the_deck_keeps_the_fr18_order_and_its_footers() -> None:
    deck = review_deck(READY, INPUTS)
    order = INPUTS.slides(READY).order
    assert deck_style_failures(deck, order, CONTEXT) == ()
    swapped = replace(deck, slides=(deck.slides[1], deck.slides[0], *deck.slides[2:]))
    assert "slide order" in deck_style_failures(swapped, order, CONTEXT)[0].detail
    bare = replace(
        deck,
        slides=tuple(
            replace(slide, footer=None) if slide.kind is SlideKind.RISKS else slide
            for slide in deck.slides
        ),
    )
    [failure] = deck_style_failures(bare, order, CONTEXT)
    assert "footer" in failure.detail


def _footer_changed(deck: SteercoDeck, kind: SlideKind, footer: Footer | None) -> SteercoDeck:
    return replace(
        deck,
        slides=tuple(
            replace(slide, footer=footer) if slide.kind is kind else slide for slide in deck.slides
        ),
    )


def test_a_slide_showing_a_number_needs_a_source_and_a_dd_mon_yyyy_date() -> None:
    deck = review_deck(READY, INPUTS)
    assert source_date_failures(deck, CONTEXT) == ()
    budget = next(slide for slide in deck.slides if slide.kind is SlideKind.BUDGET)
    page = deck.slides.index(budget) + 1
    for footer in (
        None,
        Footer("Source: Weekly Run 5-x, Program data as of 2026-11-27", str(page)),
        Footer("Program data as of 27 Nov 2026", str(page)),
        Footer("Source: 27 Nov 2026", str(page)),
        Footer("Source: Weekly Run 5-x, Program data as of 27 Foo 2026", str(page)),
    ):
        [failure] = source_date_failures(_footer_changed(deck, SlideKind.BUDGET, footer), CONTEXT)
        assert failure.check is ReadinessCheck.SOURCE_DATE
        assert (failure.location, failure.slide) == ("budget", page)
        assert "DD Mon YYYY" in failure.detail
        assert failure.fix.startswith("this cannot be edited, start a new run")


def test_a_slide_with_no_number_needs_no_source_and_date() -> None:
    deck = review_deck(READY, INPUTS)
    assert source_date_failures(_footer_changed(deck, SlideKind.READ_BACK, None), CONTEXT) == ()
    assert source_date_failures(_footer_changed(deck, SlideKind.COVER, None), CONTEXT) == ()


def test_the_pre_read_file_name_must_be_file_safe() -> None:
    assert pre_read_name_failures(CONTEXT) == ()
    [failure] = pre_read_name_failures(replace(CONTEXT, program_id="PRG ERP/2"))
    assert failure.check is ReadinessCheck.PRE_READ_NAME
    assert (failure.location, failure.slide) == (DECK, None)
    assert "PRG ERP/2_SteerCo_2026-12-02_pre-read.pptx" in failure.detail
    assert "config/programs/" in failure.fix


def test_readiness_runs_the_source_and_date_and_file_name_checks() -> None:
    inputs = replace(INPUTS, context=replace(CONTEXT, program_id="bad id"))
    assert [f.check for f in _check(READY, inputs=inputs)] == [ReadinessCheck.PRE_READ_NAME]


def test_a_number_blocks_until_it_is_justified_for_the_same_values() -> None:
    risks = READY.pack.risks.model_copy(
        update={"so_what": (PackClaim(text="It costs EUR 77,777"),)}
    )
    version = _with(risks=risks)
    [failure] = _check(version)
    assert failure.check is ReadinessCheck.NUMBER
    assert (
        f"copilot justify-number --run {RUN_ID} --location 'risks.so_what[0].text' "
        "--value 'EUR 77,777' --reason"
    ) in failure.fix
    justified = NumberJustification(
        program_id=PROGRAM_ID,
        run_id=RUN_ID,
        location="risks.so_what[0].text",
        pack_value="EUR 77,777",
        source_value="EUR 85,000.00",
        reason="Agreed",
        recorded_at=datetime(2026, 12, 3, tzinfo=UTC),
    )
    assert _check(version, justified) == ()
    other = justified.model_copy(update={"source_value": "EUR 1.00"})
    assert [f.check for f in _check(version, other)] == [ReadinessCheck.NUMBER]


def test_the_cover_message_uses_the_executive_summarys_figures() -> None:
    cover = sample_cover_message_output().model_copy(
        update={"approvals": "Approve EUR 77,777 and [[fact:contract_value.total]]"}
    )
    version = READY.next_version(READY.pack, READY.slide_notes, cover)
    found = _check(version)
    assert {f.check for f in found} == {ReadinessCheck.COVER_MESSAGE}
    assert found[0].slide is None


def test_the_message_lists_every_failure_with_its_place_and_fix() -> None:
    risks = READY.pack.risks.model_copy(update={"title": "The margin is [Name]"})
    failures = _check(_with(risks=risks))
    message = readiness_message(RUN_ID, failures)
    assert message.startswith(f"run {RUN_ID} is not ready: 2 readiness checks failed")
    assert message.count("\n- ") == 2
    assert message.count("Fix: ") == 2
    assert "slide 10, risks.title" in message


def test_a_missing_or_placeholder_cover_message_and_a_leak_in_a_bullet_block() -> None:
    for version in (
        READY.model_copy(update={"cover_message": None}),
        READY.model_copy(update={"cover_message": PLACEHOLDER_BULLETS}),
    ):
        assert [(f.check, f.location) for f in _check(version)] == [
            (ReadinessCheck.PLACEHOLDER, f"cover_message.{bullet}")
            for bullet in ("on_plan", "business_help", "approvals")
        ]
    leak = sample_cover_message_output().model_copy(update={"approvals": "The margin is thin"})
    [failure] = _check(READY.model_copy(update={"cover_message": leak}))
    assert (failure.check, failure.location) == (ReadinessCheck.TEXT, "cover_message.approvals")


def test_a_dismissed_row_that_fails_a_text_check_does_not_block() -> None:
    risks = READY.pack.risks
    leak = PackClaim(text="The margin is thin")
    hidden = risks.rows[0].model_copy(update={"risk_id": "SIG-005-003", "description": leak})
    assert _check(_with(risks=risks.model_copy(update={"rows": (*risks.rows, hidden)}))) == ()
