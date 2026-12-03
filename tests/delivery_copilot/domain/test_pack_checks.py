"""Client-text checks on the pack: blocks, the three checks per block, routing (FR-42)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from sample_pack_draft import sample_core_output, sample_previous_actions, sample_rest_output
from sample_steerco_pack import sample_registry, sample_state

from delivery_contracts.error_log import ErrorType
from delivery_contracts.pack_writer import CoreNotes
from delivery_contracts.signals import FactCitation
from delivery_contracts.steerco_pack import PackClaim, PreviousAction
from delivery_copilot.domain.client_safe import CLIENT_SAFE
from delivery_copilot.domain.number_checks import FACT_IDS_KNOWN, ProseText
from delivery_copilot.domain.pack_checks import (
    UNVERIFIED,
    CheckedPackDraft,
    TextFailure,
    check_client_text,
    check_pack_draft,
    pack_client_texts,
    pack_text_blocks,
    text_part,
    unverified_item,
)
from delivery_copilot.domain.pack_draft import PackDraft, assemble_pack_draft
from delivery_copilot.domain.pack_numbers import NUMBER_CHECK
from delivery_copilot.domain.pack_writer_inputs import PackPart


def _draft(core_notes: CoreNotes | None = None, *, rest: bool = True) -> PackDraft:
    core = sample_core_output()
    if core_notes is not None:
        core = core.model_copy(update={"notes": core_notes})
    return assemble_pack_draft(
        core,
        sample_rest_output() if rest else None,
        previous_actions=sample_previous_actions(),
        registry=sample_registry(),
        state=sample_state(),
    )


def _leaky_notes(sentence: str) -> CoreNotes:
    notes = sample_core_output().notes
    return notes.model_copy(update={"risks": (sentence,)})


# --- check_client_text: the generic entry point (pack and cover message) ---


def test_clean_text_has_no_failures() -> None:
    texts = (ProseText("cover_message.bullets[0]", "Two decisions are needed this week"),)
    assert check_client_text(texts, sample_registry()) == ()


def test_each_failing_check_of_each_text_is_one_failure() -> None:
    texts = (
        ProseText("a", "We hold [[fact:margin_vs_plan.total]] and [[fact:x.y]]"),
        ProseText("b", "fine"),
        ProseText("c", "It costs 2.6 million"),
    )
    failures = check_client_text(texts, sample_registry())
    assert [(f.location, f.result.check) for f in failures] == [
        ("a", CLIENT_SAFE),
        ("a", FACT_IDS_KNOWN),
        ("c", NUMBER_CHECK),
    ]
    assert failures[0].result.error_type is ErrorType.INTERNAL_FINANCIAL_LEAK
    assert failures[1].result.error_type is ErrorType.WRONG_CITATION
    assert failures[2].result.error_type is ErrorType.NUMBER_MISMATCH
    assert "contract_value.total" in failures[2].result.detail


# --- the pack as client-text blocks ---


def test_the_pack_becomes_blocks_of_slide_text_tables_so_whats_and_notes() -> None:
    texts = {text.location: text for text in pack_client_texts(_draft())}
    assert "executive_summary.title" in texts
    assert "budget.rows[0].figure.text" in texts
    assert "decisions[0].options[0].cost.text" in texts
    assert "milestones.so_what[0].text" in texts
    assert "decisions[0].deadline" in texts
    assert "previous_actions[0].description" in texts
    assert "notes.risks[0]" in texts
    assert "notes.decision_detail[1][0]" in texts
    assert "notes.benefits[0]" in texts
    assert texts["budget.rows[1].figure.text"].cited_fact_ids == ("approved_change_requests.total",)


def test_ids_and_kinds_are_not_client_text() -> None:
    locations = {text.location for text in pack_client_texts(_draft())}
    assert not any(location.endswith("_id") or "_ids[" in location for location in locations)
    assert "executive_summary.rag_subject_ids[0]" not in locations
    assert "milestones.rows[0].milestone_id" not in locations
    assert "change_requests[0].kind" not in locations


def test_the_sample_draft_passes_every_check() -> None:
    assert check_pack_draft(_draft(), sample_registry()) == ()


def test_a_margin_in_a_speaker_note_fails_client_safe_at_that_location() -> None:
    draft = _draft(_leaky_notes("Say the margin is EUR 312,500 so the sponsor sees the stakes"))
    registry = sample_registry()
    failures = check_pack_draft(draft, registry)
    assert [(f.location, f.result.check) for f in failures] == [
        ("notes.risks[0]", CLIENT_SAFE),
        ("notes.risks[0]", NUMBER_CHECK),
    ]


def test_an_internal_token_in_a_note_names_the_fact() -> None:
    draft = _draft(_leaky_notes("We stand at [[fact:margin_vs_plan.total]]"))
    failures = check_pack_draft(draft, sample_registry())
    client_safe = [f for f in failures if f.result.check == CLIENT_SAFE]
    assert len(client_safe) == 1
    assert "margin_vs_plan.total" in client_safe[0].result.detail


def test_a_fact_citation_of_an_internal_fact_is_a_leak() -> None:
    draft = _draft()
    rows = draft.pack.budget.rows
    cited = PackClaim(text="On plan", citations=(FactCitation(fact_id="eac.total"),))
    budget = draft.pack.budget.model_copy(
        update={"rows": (rows[0].model_copy(update={"figure": cited}), *rows[1:])}
    )
    leaky = replace(draft, pack=draft.pack.model_copy(update={"budget": budget}))
    failures = check_pack_draft(leaky, sample_registry())
    assert ("budget.rows[0].figure.text", CLIENT_SAFE) in [
        (f.location, f.result.check) for f in failures
    ]


# --- routing failures to the part that wrote them ---


@pytest.mark.parametrize(
    ("location", "part"),
    [
        ("executive_summary.title", PackPart.CORE),
        ("decisions[0].options[1].cost.text", PackPart.CORE),
        ("risks.rows[0].owner", PackPart.CORE),
        ("change_requests_title", PackPart.CORE),
        ("notes.cover[0]", PackPart.CORE),
        ("notes.decision_detail[1][0]", PackPart.CORE),
        ("budget.rows[0].figure.text", PackPart.REST),
        ("next_period[0].text", PackPart.REST),
        ("actions_title", PackPart.REST),
        ("notes.appendix[0]", PackPart.REST),
        ("benefits.title", None),
        ("previous_actions[0].description", None),
        ("notes.benefits[0]", None),
    ],
)
def test_each_location_belongs_to_the_part_that_wrote_it(
    location: str, part: PackPart | None
) -> None:
    assert text_part(location) is part


def test_code_written_text_that_fails_is_found_like_any_other() -> None:
    action = PreviousAction(
        description="Agree the contingency drawdown", due_date=sample_previous_actions()[0].due_date
    )
    draft = assemble_pack_draft(
        sample_core_output(),
        sample_rest_output(),
        previous_actions=(action,),
        registry=sample_registry(),
        state=sample_state(),
    )
    (failure,) = check_pack_draft(draft, sample_registry())
    assert failure.location == "previous_actions[0].description"
    assert text_part(failure.location) is None


# --- the checked draft ---


def test_an_unverified_item_names_the_check_and_why() -> None:
    failure = check_client_text((ProseText("notes.risks[0]", "CPI"),), sample_registry())[0]
    item = unverified_item(failure, "still failing after 2 revisions")
    assert item.location == "notes.risks[0]"
    assert item.text == (
        f"{UNVERIFIED}: failed {CLIENT_SAFE} (still failing after 2 revisions):"
        f" {failure.result.detail}"
    )


def test_an_unverified_number_item_shows_the_pack_and_source_values() -> None:
    texts = (ProseText("notes.budget[0]", "It is 2.6 million"),)
    (failure,) = check_client_text(texts, sample_registry())
    item = unverified_item(failure, "still failing after 2 revisions")
    assert "pack value 2.6 million; nearest source value EUR 2,400,000.00" in item.text


def test_a_checked_draft_is_passed_when_its_last_attempt_has_no_failure() -> None:
    failure = TextFailure(
        "a", check_client_text((ProseText("a", "CPI"),), sample_registry())[0].result
    )
    failing = CheckedPackDraft(draft=_draft(), attempts=((failure,), (failure,)), revisions=1)
    assert not failing.passed
    assert failing.unverified == (failure,)
    fixed = CheckedPackDraft(draft=_draft(), attempts=((failure,), ()), revisions=1)
    assert fixed.passed
    assert fixed.unverified == ()


def test_the_pack_and_notes_variant_gives_the_drafts_blocks() -> None:
    draft = _draft()
    assert pack_text_blocks(draft.pack, draft.notes) == pack_client_texts(draft)
