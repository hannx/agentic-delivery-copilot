"""An analyst's Claims: found by location, revised in place, kept when unverified (Story 3.9)."""

from __future__ import annotations

import logging
from typing import Any

import pytest

from delivery_contracts.analyst_output import Basis, Statement, SuspectedInjection
from delivery_contracts.claim_revision import RevisedClaim
from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.signals import FactCitation, UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import (
    Claim,
    ClaimIndex,
    UnverifiedClaim,
    analyst_claims,
    apply_claim_revisions,
    unverified_index,
)

WORK_ITEM = {"kind": "work_item", "work_item_id": "INT-1"}
SAID = {"kind": "utterance", "utterance_id": "TR-07-3-U06", "speaker_id": "P-002"}


def _statement(text: str, *citations: dict[str, str], answers: bool = False) -> dict[str, Any]:
    basis = "fact" if citations else "inference"
    return {"text": text, "basis": basis, "citations": list(citations), "answers_request": answers}


OUTPUT = RiskAnalystOutput.model_validate(
    {
        "signals": [
            {
                "category": 5,
                "anchors": {"work_item_ids": ["INT-1"]},
                "reason": _statement("Contradicted", WORK_ITEM),
            }
        ],
        "suspected_injections": [
            {"source": SAID, "reason": "It asks to hide risks"},
        ],
        "raid_entries": [
            {
                "raid_type": "Risk",
                "description": _statement('"we\'re stuck" was said', SAID, answers=True),
                "anchors": {"work_item_ids": ["INT-1"]},
                "likelihood": {"low": 4, "anchors": ["L4"], "reason": _statement("Blocked")},
                "impact": {"low": 3, "anchors": ["I3"], "reason": _statement("Slip", WORK_ITEM)},
            }
        ],
    }
)
WRONG = CheckResult.failed("speaker_ids_match", ErrorType.WRONG_SPEAKER, "said by P-018")


def test_every_statement_and_injection_reason_is_a_claim_at_its_location() -> None:
    claims = analyst_claims(OUTPUT)

    assert [claim.location for claim in claims] == [
        "signals[0].reason",
        "suspected_injections[0].reason",
        "raid_entries[0].description",
        "raid_entries[0].likelihood.reason",
        "raid_entries[0].impact.reason",
    ]
    injection = claims[1]
    assert injection.is_injection_reason
    assert injection.citations == (
        UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="P-002"),
    )
    assert claims[2].basis is Basis.FACT
    assert not claims[2].is_injection_reason
    assert claims[0].key == ("Contradicted", (WorkItemCitation(work_item_id="INT-1"),))


def _revision(location: str, text: str, *citations: Any) -> RevisedClaim:
    return RevisedClaim(location=location, text=text, citations=citations)


def test_a_revision_replaces_text_and_citations_and_keeps_basis_and_answers() -> None:
    right = UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="P-018")
    revised = apply_claim_revisions(
        OUTPUT,
        [_revision("raid_entries[0].description", "It was said", right)],
        {"raid_entries[0].description"},
    )

    description = revised.raid_entries[0].description
    assert description == Statement(
        text="It was said", basis=Basis.FACT, citations=(right,), answers_request=True
    )
    # Every other Claim stays where and as it was.
    assert analyst_claims(revised)[:2] == analyst_claims(OUTPUT)[:2]
    assert analyst_claims(revised)[3:] == analyst_claims(OUTPUT)[3:]


def test_a_revision_at_a_location_that_did_not_fail_or_does_not_exist_is_ignored() -> None:
    revisions = [
        _revision("signals[0].reason", "Changed", WorkItemCitation(work_item_id="INT-1")),
        _revision("signals[7].reason", "Nowhere"),
    ]
    assert apply_claim_revisions(OUTPUT, revisions, {"raid_entries[0].description"}) == OUTPUT


def test_a_revision_that_does_not_validate_is_dropped_and_the_others_applied() -> None:
    revisions = [
        # A Signal needs a Citation: this result does not validate.
        _revision("signals[0].reason", "No evidence"),
        # A fact needs a Citation too.
        _revision("raid_entries[0].description", "No evidence"),
        _revision("raid_entries[0].impact.reason", "Slips", FactCitation(fact_id="a.b")),
    ]
    locations = {
        "signals[0].reason",
        "raid_entries[0].description",
        "raid_entries[0].impact.reason",
    }

    revised = apply_claim_revisions(OUTPUT, revisions, locations)

    assert revised.signals == OUTPUT.signals
    assert revised.raid_entries[0].description == OUTPUT.raid_entries[0].description
    impact = revised.raid_entries[0].impact
    assert impact is not None
    assert impact.reason.text == "Slips"


def test_only_the_first_revision_of_a_location_is_applied() -> None:
    work_item = WorkItemCitation(work_item_id="INT-1")
    revisions = [
        _revision("signals[0].reason", "First", work_item),
        _revision("signals[0].reason", "Second", work_item),
    ]
    revised = apply_claim_revisions(OUTPUT, revisions, {"signals[0].reason"})
    assert revised.signals[0].reason.text == "First"


def test_an_injection_reason_is_revised_with_its_one_source_or_keeps_it() -> None:
    location = "suspected_injections[0].reason"
    other = WorkItemCitation(work_item_id="INT-2")

    kept = apply_claim_revisions(OUTPUT, [_revision(location, "Asks to hide")], {location})
    moved = apply_claim_revisions(OUTPUT, [_revision(location, "Asks", other)], {location})
    two = apply_claim_revisions(
        OUTPUT, [_revision(location, "Asks", other, FactCitation(fact_id="a.b"))], {location}
    )

    assert kept.suspected_injections[0] == SuspectedInjection(
        source=OUTPUT.suspected_injections[0].source, reason="Asks to hide"
    )
    assert moved.suspected_injections[0] == SuspectedInjection(source=other, reason="Asks")
    assert two == OUTPUT  # an injection cites exactly one source: dropped


def test_an_unverified_claims_reason_names_each_failed_check_and_the_note() -> None:
    claim = analyst_claims(OUTPUT)[2]
    numbers = CheckResult.failed("no_literal_numbers", ErrorType.NUMBER_MISMATCH, "in: x")

    assert UnverifiedClaim(claim, (WRONG,)).reason == "speaker_ids_match: said by P-018"
    assert UnverifiedClaim(claim, (WRONG, numbers), "not revised").reason == (
        "speaker_ids_match: said by P-018; no_literal_numbers: in: x; not revised"
    )


def test_the_index_finds_a_statement_or_injection_by_text_and_citations() -> None:
    claims = analyst_claims(OUTPUT)
    part = AgentPartResult(
        "risk",
        AgentRole.RISK_ANALYST,
        AgentPartStatus.COMPLETED,
        OUTPUT,
        unverified_claims=(
            UnverifiedClaim(claims[2], (WRONG,)),
            UnverifiedClaim(claims[1], (WRONG,), "a note"),
        ),
    )

    index = unverified_index(None, part)

    assert index.statement(OUTPUT.raid_entries[0].description) == "speaker_ids_match: said by P-018"
    assert index.injection(OUTPUT.suspected_injections[0]) == (
        "speaker_ids_match: said by P-018; a note"
    )
    assert index.statement(OUTPUT.signals[0].reason) is None
    assert ClaimIndex().reason("x", ()) is None


def test_the_first_reason_of_equal_claims_is_kept() -> None:
    claim = Claim("signals[0].reason", "Same", ())
    first = AgentPartResult(
        "risk",
        AgentRole.RISK_ANALYST,
        AgentPartStatus.COMPLETED,
        unverified_claims=(UnverifiedClaim(claim, (WRONG,), "first"),),
    )
    second = AgentPartResult(
        "scope",
        AgentRole.SCOPE_ANALYST,
        AgentPartStatus.COMPLETED,
        unverified_claims=(UnverifiedClaim(claim, (WRONG,), "second"),),
    )
    assert unverified_index(first, second).reason("Same", ()) == (
        "speaker_ids_match: said by P-018; first"
    )


def test_a_revision_dropping_every_citation_of_a_cited_claim_is_dropped_and_counted(
    caplog: pytest.LogCaptureFixture,
) -> None:
    location = "raid_entries[0].impact.reason"  # an inference citing a Work Item
    with caplog.at_level(logging.INFO, logger="delivery_copilot.domain.claims"):
        revised = apply_claim_revisions(OUTPUT, [_revision(location, "Slips")], {location})

    assert revised == OUTPUT
    assert [r.getMessage() for r in caplog.records] == ["claim revisions dropped: 1"]
