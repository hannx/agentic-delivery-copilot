"""The verification gate's code checks of one Claim (Story 3.9, AD-7, G-1, G-8).

The records copy the seed 42 week 7 Integrations meeting: the Process Owner (P-002) speaks
about tax reports (U05), then the Integration Architect (P-018) says the Tax API sentence
(U06). Expected results are the I/O matrix of the story, checked by hand.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import anyio
import pytest
from demo_fake_run import in_process_source

from delivery_contracts.boundary import ValidationResult
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation, WorkItemCitation
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.claim_checks import (
    ClaimRecords,
    ClaimRules,
    check_claim,
    citations_exist,
    quotes_match,
    speaker_ids_match,
)
from delivery_copilot.domain.claims import Claim
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import mark_week_text

WorkItemFactory = Callable[..., WorkItem]

TAX_QUOTE = "If the Tax API gateway isn't up by Wednesday, we're stuck."
U05 = "TR-07-3-U05"
U06 = "TR-07-3-U06"
OWNER = "P-002"
ARCHITECT = "P-018"
MARGIN = "margin_vs_plan.program"

TRANSCRIPT = Transcript.model_validate(
    {
        "transcript_id": "TR-07-3",
        "week": 7,
        "held_at": datetime(2026, 4, 14, 15, tzinfo=UTC),
        "participants": [
            {"speaker_id": "P-017", "role": "Workstream Lead"},
            {"speaker_id": ARCHITECT, "role": "Integration Architect"},
            {"speaker_id": OWNER, "role": "Process Owner"},
        ],
        "utterances": [
            {
                "utterance_id": U05,
                "speaker_id": OWNER,
                "text": "If the tax reports aren't out by Wednesday, we're stuck with the VAT"
                " return.",
            },
            {"utterance_id": U06, "speaker_id": ARCHITECT, "text": TAX_QUOTE},
        ],
    }
)


@pytest.fixture
def records(work_item: WorkItemFactory) -> ClaimRecords:
    item = work_item(
        "INT-877",
        title="Design warehouse scanner interface",
        description="Waits for the client\N{RIGHT SINGLE QUOTATION MARK}s certificate",
    )
    snapshot = mark_week_text(
        WeekSnapshot(
            program_id="PRG-ERP",
            week=7,
            datasets={
                "transcripts": ValidationResult(valid=(TRANSCRIPT,), quarantined=()),
                "work_items": ValidationResult(valid=(item,), quarantined=()),
            },
            gaps=(),
        )
    )
    registry = FactRegistry()
    registry.add(
        Fact.model_validate(
            {
                "fact_id": MARGIN,
                "value": Decimal("-0.02"),
                "unit": FactUnit.PERCENT,
                "sources": (SourceReference(dataset="contract"),),
            }
        )
    )
    return ClaimRecords.from_snapshot(snapshot, (), registry)


def _said(utterance_id: str, speaker_id: str) -> UtteranceCitation:
    return UtteranceCitation(utterance_id=utterance_id, speaker_id=speaker_id)


def _claim(text: str, *citations: Citation) -> Claim:
    return Claim("raid_entries[0].description", text, citations)


def _results(claim: Claim, records: ClaimRecords, **rules: Any) -> dict[str, Any]:
    return {r.check: r for r in check_claim(claim, records, ClaimRules(**rules))}


def test_the_records_hold_the_weeks_utterances_and_work_items_unmarked(
    records: ClaimRecords,
) -> None:
    assert set(records.utterances) == {U05, U06}
    assert records.utterances[U06].speaker_id == ARCHITECT
    assert records.utterances[U06].words[:3] == ("if", "the", "tax")
    assert "untrusted" not in " ".join(records.utterances[U06].words)
    assert records.work_items["INT-877"][0] == ("design", "warehouse", "scanner", "interface")
    assert {"INT-877", U06, OWNER, ARCHITECT} <= records.known_ids


def test_a_correct_claim_passes_every_check(records: ClaimRecords) -> None:
    claim = _claim(f'The architect said "{TAX_QUOTE}"', _said(U06, ARCHITECT))

    results = check_claim(claim, records, ClaimRules())

    assert [r.check for r in results] == [
        "citations_exist",
        "speaker_ids_match",
        "quotes_match",
        "no_literal_numbers",
        "fact_ids_known",
        "no_person_named",
        "no_person_evaluated",
    ]
    assert all(r.passed for r in results)


def test_the_tax_api_misattribution_fails_speaker_ids_match(records: ClaimRecords) -> None:
    claim = _claim(f'The Process Owner said "{TAX_QUOTE}"', _said(U06, OWNER))

    results = _results(claim, records)

    speaker = results["speaker_ids_match"]
    assert speaker.error_type is ErrorType.WRONG_SPEAKER
    assert speaker.source_refs == (U06, OWNER, ARCHITECT)
    assert speaker.detail == (
        f"utterance {U06} was said by Speaker ID {ARCHITECT}, not Speaker ID {OWNER}"
    )
    assert results["quotes_match"].passed  # the quote is in the utterance it cites
    assert TAX_QUOTE not in speaker.detail


def test_a_quote_cited_to_the_wrong_utterance_fails_quotes_match_as_wrong_speaker(
    records: ClaimRecords,
) -> None:
    claim = _claim(f'"{TAX_QUOTE}"', _said(U05, OWNER))

    results = _results(claim, records)

    assert results["speaker_ids_match"].passed
    quotes = results["quotes_match"]
    assert quotes.error_type is ErrorType.WRONG_SPEAKER
    assert quotes.source_refs == (U06, ARCHITECT)
    assert U06 in quotes.detail
    assert ARCHITECT in quotes.detail
    assert "Tax API" not in quotes.detail


def test_a_quote_said_nowhere_fails_as_a_wrong_citation(records: ClaimRecords) -> None:
    quotes = _results(_claim('"the gateway is fine"', _said(U06, ARCHITECT)), records)[
        "quotes_match"
    ]
    assert quotes.error_type is ErrorType.WRONG_CITATION
    assert quotes.detail == "1 quote is not word for word in any cited source"
    two = _results(_claim('"no" and "never"', _said(U06, ARCHITECT)), records)["quotes_match"]
    assert two.detail == "2 quotes are not word for word in any cited source"
    assert quotes.source_refs == ()


def test_a_quote_said_by_a_cited_speaker_elsewhere_is_a_wrong_citation(
    records: ClaimRecords,
) -> None:
    # U06 is said by P-018, whom the Claim cites (on the wrong utterance): not misattributed.
    claim = _claim(f'"{TAX_QUOTE}"', _said(U05, ARCHITECT))
    assert _results(claim, records)["quotes_match"].error_type is ErrorType.WRONG_CITATION


def test_quotes_ignore_case_apostrophe_style_and_curly_quotes(records: ClaimRecords) -> None:
    curly = (
        "\N{LEFT DOUBLE QUOTATION MARK}if the tax api gateway isn\N{RIGHT SINGLE QUOTATION MARK}t"
        " up\N{RIGHT DOUBLE QUOTATION MARK}"
    )
    title = '"design warehouse scanner" and "client\'s certificate"'

    assert _results(_claim(curly, _said(U06, ARCHITECT)), records)["quotes_match"].passed
    work_item = WorkItemCitation(work_item_id="INT-877")
    assert _results(_claim(title, work_item), records)["quotes_match"].passed


def test_a_quote_must_be_whole_words_in_order(records: ClaimRecords) -> None:
    for quote in ('"gate"', '"stuck we\'re"'):
        claim = _claim(quote, _said(U06, ARCHITECT))
        assert not _results(claim, records)["quotes_match"].passed, quote


def test_an_unknown_citation_fails_citations_exist(records: ClaimRecords) -> None:
    claim = _claim(
        "Blocked",
        WorkItemCitation(work_item_id="INT-999"),
        _said("TR-07-3-U99", OWNER),
        WorkItemCitation(work_item_id="Somebody"),
    )

    result = citations_exist(claim, records)

    assert result.error_type is ErrorType.WRONG_CITATION
    assert result.source_refs == ("INT-999", "TR-07-3-U99")
    assert result.detail == (
        "cites no record of the run: Work Item INT-999, utterance TR-07-3-U99,"
        " Work Item an ID not shaped like a record ID"
    )
    # An unknown utterance has no speaker to compare with.
    assert speaker_ids_match(claim, records).passed


def test_fact_citations_are_checked_by_fact_ids_known(records: ClaimRecords) -> None:
    known = _claim(f"Margin is [[fact:{MARGIN}]]", FactCitation(fact_id=MARGIN))
    unknown = _claim("Margin moved", FactCitation(fact_id="margin_vs_plan.ws_x"))

    assert all(r.passed for r in check_claim(known, records, ClaimRules()))
    results = _results(unknown, records)
    assert results["citations_exist"].passed
    assert results["fact_ids_known"].error_type is ErrorType.WRONG_CITATION


def test_the_number_check_follows_the_steps_rules(records: ClaimRecords) -> None:
    claim = _claim('Likelihood L4: "we lost 3 days"', _said(U06, ARCHITECT))

    assert _results(claim, records)["no_literal_numbers"].passed
    strict = _results(claim, records, allow_quotes=False, allow_anchor_ids=False)
    numbers = strict["no_literal_numbers"]
    assert numbers.error_type is ErrorType.NUMBER_MISMATCH
    assert numbers.detail == "literal numbers written by the agent in: this Claim"


def test_a_name_or_a_judgement_of_a_person_fails_its_check(records: ClaimRecords) -> None:
    named = _results(_claim("Nell says the load is late"), records)["no_person_named"]
    judged = _results(_claim("The lead is incompetent"), records)["no_person_evaluated"]

    assert named.error_type is ErrorType.PERSON_NAMED
    assert judged.error_type is ErrorType.PERSON_EVALUATED


def test_empty_records_find_no_citation(records: ClaimRecords) -> None:
    del records
    empty = ClaimRecords()
    assert not citations_exist(_claim("x", _said(U06, ARCHITECT)), empty).passed
    assert quotes_match(_claim('"x"'), empty).error_type is ErrorType.WRONG_CITATION
    assert quotes_match(_claim('""'), empty).passed  # an empty quote has no words


def test_the_records_hold_the_programs_approved_change_requests() -> None:
    snapshot = anyio.run(
        in_process_source(SourceConfig(module="mcp_delivery_data.server")).load_week, "PRG-ERP", 5
    )
    records = ClaimRecords.from_snapshot(snapshot, (), FactRegistry())
    assert records.change_request_ids == {"CR-001", "CR-002"}
