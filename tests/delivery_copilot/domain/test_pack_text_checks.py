"""Every text check of the SteerCo Pack: Citations, people, internal IDs, quotes (FR-20, G-5)."""

from __future__ import annotations

from dataclasses import replace

import pytest
from sample_pack_draft import sample_cover_message_output, sample_draft
from sample_steerco_pack import sample_registry, sample_state

from delivery_contracts.signals import UtteranceCitation, WorkItemCitation
from delivery_contracts.steerco_pack import PackClaim, SteercoPack
from delivery_copilot.domain.claim_checks import ClaimRecords, SpokenText, claim_words
from delivery_copilot.domain.pack_draft import PackDraft
from delivery_copilot.domain.pack_text_checks import (
    KNOWN_IDS,
    NO_INTERNAL_IDS,
    NO_TRANSCRIPT_QUOTE,
    check_pack_text,
    unverified_pack_claims,
)

SAID = "Honestly we just want one more small export format before the go live weekend"
RECORDS = ClaimRecords(
    utterances={"TR-07-3-U06": SpokenText("SPK-01", claim_words(SAID))},
    work_items={
        "WI-142": (claim_words("Run the second data migration rehearsal for the finance team"),),
        "WI-207": (claim_words("Vendor API"),),
    },
    registry=sample_registry(),
    change_request_ids=frozenset({"CR-007"}),
)


def _found(
    draft: PackDraft, records: ClaimRecords = RECORDS, **cover: str
) -> list[tuple[str, str]]:
    bullets = sample_cover_message_output().model_copy(update=cover)
    failures = check_pack_text(draft.pack, draft.notes, bullets, sample_state(), records)
    return [(failure.location, failure.result.check) for failure in failures]


def _with_appendix(claim: PackClaim) -> PackDraft:
    draft = sample_draft()
    appendix = draft.pack.appendix.model_copy(update={"claims": (claim,)})
    return replace(draft, pack=draft.pack.model_copy(update={"appendix": appendix}))


def _with_text(text: str) -> PackDraft:
    return _with_appendix(PackClaim(text=text))


def _with_pack(**changes: object) -> PackDraft:
    draft = sample_draft()
    return replace(draft, pack=draft.pack.model_copy(update=changes))


CLAIM = "appendix.claims[0].text"


def test_the_sample_draft_passes_every_check() -> None:
    assert _found(sample_draft()) == []


@pytest.mark.parametrize(
    ("claim", "check"),
    [
        (
            PackClaim(text="Late", citations=(WorkItemCitation(work_item_id="WI-999"),)),
            "citations_exist",
        ),
        (
            PackClaim(
                text="Late",
                citations=(UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="SPK-02"),),
            ),
            "speaker_ids_match",
        ),
        (
            PackClaim(
                text='The team said "all is well"',
                citations=(WorkItemCitation(work_item_id="WI-142"),),
            ),
            "quotes_match",
        ),
        (PackClaim(text="Rosalind will confirm the date"), "no_person_named"),
        (PackClaim(text="The vendor lead dropped the ball"), "no_person_evaluated"),
        (PackClaim(text="The margin is thin"), "client_safe"),
        (PackClaim(text="It costs EUR 77,777"), "number_check"),
    ],
)
def test_a_claim_gets_the_citation_people_and_client_text_checks(
    claim: PackClaim, check: str
) -> None:
    assert _found(_with_appendix(claim)) == [(CLAIM, check)]


@pytest.mark.parametrize(
    "text",
    [
        "Blocked by WI-142 today",
        "Blocked by wi-142 today",
        "Blocked by WI\N{NON-BREAKING HYPHEN}142 today",
        "Blocked by WI-555 today",  # no such Work Item, but shaped like one
        "Raised by SPK-01",
        "See TR-07-3-U06",
        "See SIG-004-001",
    ],
)
def test_no_internal_id_may_be_written_in_client_text(text: str) -> None:
    assert (CLAIM, NO_INTERNAL_IDS) in _found(_with_text(text))


def test_a_milestone_id_is_not_internal() -> None:
    assert _found(_with_text("MS-03 is on plan and CR-007 is approved")) == []


@pytest.mark.parametrize(
    "text",
    [
        "The client calls it a \N{LEFT SINGLE QUOTATION MARK}small export"
        "\N{RIGHT SINGLE QUOTATION MARK} for now",
        "The client calls it a 'small export' for now",
        "They want one more small export format before the go live weekend",
    ],
)
def test_a_transcript_quote_is_found_with_or_without_quote_marks(text: str) -> None:
    assert _found(_with_text(text)) == [(CLAIM, NO_TRANSCRIPT_QUOTE)]


def test_a_work_item_title_read_out_in_a_meeting_is_not_a_quote() -> None:
    title = "run the second data migration rehearsal for the finance team"
    said = {**RECORDS.utterances, "TR-07-3-U07": SpokenText("SPK-01", claim_words(f"We {title}"))}
    assert _found(_with_text(f"Next: {title}"), replace(RECORDS, utterances=said)) == []


def test_an_owner_may_be_a_person_but_never_an_internal_id() -> None:
    pack = sample_draft().pack

    def owned(owner: str) -> PackDraft:
        return _with_pack(
            decisions=(pack.decisions[0].model_copy(update={"owner": owner}), *pack.decisions[1:])
        )

    assert _found(owned("Rosalind Valecourt")) == []
    assert _found(owned("SPK-01")) == [("decisions[0].owner", NO_INTERNAL_IDS)]


def test_notes_and_the_cover_message_are_checked_too() -> None:
    draft = sample_draft()
    first = replace(draft.notes[0], sentences=("Thank Rosalind first.",))
    draft = replace(draft, notes=(first, *draft.notes[1:]))
    assert _found(draft, approvals="Approve WI-142") == [
        ("notes.cover[0]", "no_person_named"),
        ("cover_message.approvals", NO_INTERNAL_IDS),
    ]


def test_every_id_is_a_review_item_or_an_approved_change_request() -> None:
    pack = sample_draft().pack
    rows = (pack.risks.rows[0].model_copy(update={"risk_id": "SIG-009-009"}),)
    changes = (
        pack.change_requests[0],
        pack.change_requests[1].model_copy(update={"change_request_id": "WI-142"}),
    )
    draft = _with_pack(risks=pack.risks.model_copy(update={"rows": rows}), change_requests=changes)
    assert _found(draft) == [
        ("risks.rows[0].risk_id", KNOWN_IDS),
        ("change_requests[1].change_request_id", KNOWN_IDS),
    ]


def test_a_failing_claim_is_found_by_its_text_and_citations() -> None:
    draft = _with_text("The margin is thin")
    failures = check_pack_text(draft.pack, draft.notes, None, sample_state(), RECORDS)
    index = unverified_pack_claims(draft.pack, failures)
    assert "client_safe" in (index.reason("The margin is thin", ()) or "")
    pack: SteercoPack = draft.pack
    assert index.reason(pack.executive_summary.claims[0].text, ()) is None
