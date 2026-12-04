"""The readiness checks of the SteerCo Pack: every failure, its place and its fix (FR-27)."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, datetime

import pytest
from sample_pack_checks import leak_registry
from sample_pack_draft import ready_version, sample_cover_message_output
from sample_steerco_pack import CONTEXT, PROGRAM_ID, RUN_ID, sample_records, sample_state

from delivery_contracts.steerco_pack import PackClaim, SteercoPack
from delivery_copilot.domain.number_justifications import NumberJustification
from delivery_copilot.domain.overrides import EffectiveState
from delivery_copilot.domain.pack_readiness import (
    ReadinessCheck,
    ReadinessFailure,
    check_readiness,
    deck_style_failures,
    readiness_message,
)
from delivery_copilot.domain.pack_review import PackReviewInputs, review_deck
from delivery_copilot.domain.pack_versions import PackVersion
from delivery_copilot.domain.steerco_deck_view import SlideKind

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


def test_an_unknown_id_is_fixed_by_a_new_run() -> None:
    row = READY.pack.risks.rows[0].model_copy(update={"risk_id": "SIG-009-009"})
    risks = READY.pack.risks.model_copy(update={"rows": (row,)})
    [failure] = _check(_with(risks=risks))
    assert failure.check is ReadinessCheck.TEXT
    assert f"copilot run --program {PROGRAM_ID} --week 5" in readiness_message(
        RUN_ID, (failure,)
    ).replace("<program>", PROGRAM_ID)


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
    ],
)
def test_an_action_title_is_one_sentence_of_at_most_15_words(title: str) -> None:
    risks = READY.pack.risks.model_copy(update={"title": title})
    [failure] = _check(_with(risks=risks))
    assert (failure.check, failure.location) == (ReadinessCheck.STYLE, "risks.title")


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
