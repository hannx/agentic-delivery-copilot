"""Code assembles and checks the cover message: statuses, plain text, open items (5.4)."""

from __future__ import annotations

from dataclasses import replace
from datetime import date
from decimal import Decimal

import pytest
from sample_pack_draft import sample_cover_message_output, sample_inputs
from sample_steerco_pack import sample_pack, sample_registry, sample_state

from delivery_contracts.cover_message import CoverMessageOutput
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import (
    Fact,
    FactAudience,
    FactRegistry,
    FactUnit,
    SourceReference,
)
from delivery_contracts.steerco_pack import ExecutiveSummary, PackClaim
from delivery_copilot.domain.client_safe import CLIENT_SAFE
from delivery_copilot.domain.cover_message import (
    BULLET_LABELS,
    COVER_MESSAGE_MATCHES_SUMMARY,
    CoverMessage,
    SubjectStatus,
    assemble_cover_message,
    check_cover_message_matches_summary,
    cover_message_open_items,
    slide_fact_ids,
    subject_statuses,
)
from delivery_copilot.domain.pack_checks import UNVERIFIED
from delivery_copilot.domain.pack_draft import OpenItem

SUMMARY = sample_pack().executive_summary
SLIP = "schedule_variance_time.ms_03"
STATUSES = (
    SubjectStatus("WS-INT", "Integrations", "AMBER"),
    SubjectStatus("WS-FIN", "Finance", "GREEN"),
    SubjectStatus("WS-TST", "Testing", "AMBER"),
)


def _bullets(**changes: str) -> CoverMessageOutput:
    return sample_cover_message_output().model_copy(update=changes)


def _message(
    bullets: CoverMessageOutput | None = None, summary: ExecutiveSummary = SUMMARY
) -> CoverMessage:
    return assemble_cover_message(bullets or _bullets(), sample_inputs(), summary)


def _check(
    bullets: CoverMessageOutput,
    statuses: tuple[SubjectStatus, ...] = STATUSES,
    summary: ExecutiveSummary = SUMMARY,
    registry: FactRegistry | None = None,
) -> str:
    result = check_cover_message_matches_summary(
        bullets, statuses, summary, sample_state(), registry or sample_registry()
    )
    assert not result.passed
    assert result.check == COVER_MESSAGE_MATCHES_SUMMARY
    assert result.error_type is ErrorType.NUMBER_MISMATCH
    return result.detail


# --- statuses and slide facts ---


def test_the_statuses_are_the_slides_subjects_in_slide_order_with_effective_values() -> None:
    assert subject_statuses(SUMMARY, sample_state()) == STATUSES


def test_an_overridden_status_shows_its_effective_value_and_an_unknown_id_a_placeholder() -> None:
    summary = ExecutiveSummary(title="Status", rag_subject_ids=("MS-03", "WS-XYZ"))
    assert subject_statuses(summary, sample_state()) == (
        SubjectStatus("MS-03", "Milestone MS-03", "RED"),
        SubjectStatus("WS-XYZ", "WS-XYZ", "[Status]"),
    )


def test_the_slide_facts_are_its_title_and_claim_tokens_once_each_in_order() -> None:
    summary = ExecutiveSummary(
        title="[[fact:b.total]] then [[fact:a.total]]",
        claims=(PackClaim(text="[[fact:a.total]] and [[fact:c.total]]"),),
    )
    assert slide_fact_ids(summary) == ("b.total", "a.total", "c.total")


# --- the plain text ---


def test_the_happy_path_text_has_the_intro_heading_statuses_and_resolved_tokens() -> None:
    message = _message()
    bullets = sample_cover_message_output()
    assert message.text == (
        "SteerCo Pack for Synthetic ERP Programme: meeting on 02 Dec 2026\n"
        "\n"
        "Executive Summary\n"
        "- Where we are on plan: Integrations: AMBER; Finance: GREEN; Testing: AMBER. "
        f"{bullets.on_plan.replace(f'[[fact:{SLIP}]]', '1.5000 weeks')}\n"
        f"- Where we need your help: {bullets.business_help}\n"
        f"- For approval at the meeting: {bullets.approvals}\n"
    )
    assert message.bullets == bullets
    assert message.statuses == STATUSES
    assert message.open_items == ()
    assert message.check.passed
    assert message.check.check == COVER_MESSAGE_MATCHES_SUMMARY
    assert "[[fact:" not in message.text
    assert "WI-" not in message.text


def test_no_rag_subjects_leaves_bullet_one_without_a_status_line() -> None:
    summary = SUMMARY.model_copy(update={"rag_subject_ids": ()})
    message = _message(summary=summary)
    assert message.statuses == ()
    assert "- Where we are on plan: The second" in message.text
    assert message.check.passed


def test_an_unknown_token_shows_missing_figure_and_is_an_open_item() -> None:
    message = _message(_bullets(business_help="Help with [[fact:eac.total]] now"))
    assert "- Where we need your help: Help with [Missing figure] now\n" in message.text
    assert OpenItem("cover_message.business_help", "[Missing figure] for fact eac.total") in (
        message.open_items
    )
    assert not message.check.passed


def test_the_meeting_date_is_written_as_on_the_deck() -> None:
    inputs = replace(sample_inputs(), program_name="P", meeting_date=date(2026, 12, 8))
    message = assemble_cover_message(_bullets(), inputs, SUMMARY)
    assert message.text.startswith("SteerCo Pack for P: meeting on 08 Dec 2026\n")


# --- open items ---


def test_a_placeholder_is_an_open_item_with_its_bullet() -> None:
    items = cover_message_open_items(
        _bullets(approvals="[Owner] to approve the rehearsal by [Decision deadline]"),
        STATUSES,
        sample_registry(),
    )
    assert items == (
        OpenItem("cover_message.approvals", "[Owner]"),
        OpenItem("cover_message.approvals", "[Decision deadline]"),
    )


def test_a_malformed_token_and_an_unknown_status_are_open_items() -> None:
    statuses = (SubjectStatus("WS-XYZ", "WS-XYZ", "[Status]"),)
    items = cover_message_open_items(
        _bullets(on_plan="Late by [[fact:Bad Id]]"), statuses, sample_registry()
    )
    assert items == (
        OpenItem("cover_message.statuses[0]", "[Status]"),
        OpenItem("cover_message.on_plan", "[Missing figure] for a malformed fact token"),
    )


# --- the check ---


def test_a_registered_token_not_on_the_slide_fails_naming_the_fact_and_bullet() -> None:
    detail = _check(_bullets(business_help="Penalty is [[fact:penalty_exposure.total]]"))
    assert "penalty_exposure.total" in detail
    assert "cover_message.business_help" in detail


def test_fewer_figures_than_the_slide_pass() -> None:
    result = check_cover_message_matches_summary(
        _bullets(on_plan="The rehearsal slipped"),
        STATUSES,
        SUMMARY,
        sample_state(),
        sample_registry(),
    )
    assert result.passed


def test_a_typed_digit_fails_naming_the_bullet() -> None:
    detail = _check(_bullets(on_plan="The rehearsal slipped by 3 weeks"))
    assert "typed digits" in detail
    assert "cover_message.on_plan" in detail
    assert "3 weeks" not in detail


@pytest.mark.parametrize("text", ["We are Green overall", "Testing is AMBER", "red flags"])
def test_a_rag_word_fails_because_statuses_come_from_code(text: str) -> None:
    detail = _check(_bullets(business_help=text))
    assert "RAG words in: cover_message.business_help" in detail
    assert "statuses come from code" in detail


def test_a_malformed_token_fails_without_echoing_it() -> None:
    detail = _check(_bullets(approvals="Approve [[fact:Bad Id]]"))
    assert "malformed fact tokens in: cover_message.approvals" in detail
    assert "Bad Id" not in detail


def test_statuses_other_than_the_slides_fail() -> None:
    wrong = (SubjectStatus("WS-INT", "Integrations", "GREEN"), *STATUSES[1:])
    detail = _check(_bullets(), wrong)
    assert "statuses are not the Executive summary's RAG subjects" in detail


def test_every_problem_is_listed() -> None:
    detail = _check(
        _bullets(
            on_plan="Green, [[fact:penalty_exposure.total]] and 3 weeks",
            approvals="[[fact:Bad]]",
        )
    )
    assert detail.count("; ") == 3


def test_the_bullet_labels_follow_the_output_fields_in_order() -> None:
    assert tuple(BULLET_LABELS) == tuple(CoverMessageOutput.model_fields)


@pytest.mark.parametrize(("fact_id", "registered"), [("eac.total", False), ("eac.total", True)])
def test_a_slide_token_that_is_unregistered_or_internal_fails_naming_the_fact(
    fact_id: str, registered: bool
) -> None:
    registry = sample_registry()
    if registered:
        registry.add(
            Fact.model_validate(
                {
                    "fact_id": fact_id,
                    "value": Decimal("2650000"),
                    "unit": FactUnit.MONEY,
                    "currency": "EUR",
                    "sources": (SourceReference(dataset="contract"),),
                }
            )
        )
        assert registry.get(fact_id).audience is FactAudience.INTERNAL
    summary = SUMMARY.model_copy(update={"title": f"{SUMMARY.title} at [[fact:{fact_id}]]"})
    detail = _check(
        _bullets(business_help=f"Exposure is [[fact:{fact_id}]]"),
        summary=summary,
        registry=registry,
    )
    assert f"{fact_id} (in cover_message.business_help)" in detail


@pytest.mark.parametrize("brk", ["\n", "\r"])
def test_a_line_break_in_a_bullet_fails(brk: str) -> None:
    detail = _check(_bullets(approvals=f"Approve the rehearsal{brk}- Forged: line"))
    assert "line breaks in: cover_message.approvals" in detail


def test_a_half_formed_token_fails_as_malformed() -> None:
    detail = _check(_bullets(business_help="Exposure is [[fact:eac.total]"))
    assert "malformed fact tokens in: cover_message.business_help" in detail


# --- client-text checks (Story 5.5, FR-42) on the cover message ---


def test_a_clean_note_passes_the_client_text_checks() -> None:
    assert _message().client_checks == ()


def test_an_internal_term_in_a_bullet_is_a_leak_kept_as_an_unverified_open_item() -> None:
    message = _message(_bullets(business_help="Our margin is under pressure this month"))
    (failure,) = message.client_checks
    assert failure.location == "cover_message.business_help"
    assert failure.result.check == CLIENT_SAFE
    assert failure.result.error_type is ErrorType.INTERNAL_FINANCIAL_LEAK
    (item,) = message.open_items
    assert item.location == "cover_message.business_help"
    assert item.text.startswith(f"{UNVERIFIED}: failed {CLIENT_SAFE}")


def test_an_internal_fact_token_in_a_bullet_fails_the_client_safe_check() -> None:
    message = _message(_bullets(approvals="Approve the plan at [[fact:margin_vs_plan.total]]"))
    checks = {(f.location, f.result.check) for f in message.client_checks}
    assert ("cover_message.approvals", CLIENT_SAFE) in checks
