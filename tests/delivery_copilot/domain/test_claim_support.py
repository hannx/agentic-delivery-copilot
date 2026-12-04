"""Which Claims need a support verdict, the text they are judged with, and the fixed reasons."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime

import pytest

from delivery_contracts.analyst_output import Basis
from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.context import Dependency
from delivery_contracts.error_log import ErrorType
from delivery_contracts.program import Program
from delivery_contracts.signals import Citation, FactCitation, UtteranceCitation, WorkItemCitation
from delivery_contracts.support_verifier import SupportFinding
from delivery_contracts.transcripts import Participant, Transcript, Utterance
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.claim_support import (
    CITATION_SUPPORT,
    cited_texts,
    support_pair,
    support_result,
)
from delivery_copilot.domain.claims import Claim
from delivery_copilot.domain.runs import WeekSnapshot
from delivery_copilot.domain.untrusted_text import mark_untrusted

SAID = UtteranceCitation(utterance_id="TR-07-3-U06", speaker_id="P-018")
SNAPSHOT = WeekSnapshot(
    program_id="PRG-ERP",
    week=7,
    datasets={
        "transcripts": ValidationResult(
            valid=(
                Transcript(
                    transcript_id="TR-07-3",
                    week=7,
                    held_at=datetime(2026, 4, 14, 15, tzinfo=UTC),
                    participants=(Participant(speaker_id="P-018", role="Integration Architect"),),
                    utterances=(
                        Utterance(
                            utterance_id="TR-07-3-U06",
                            speaker_id="P-018",
                            text=mark_untrusted("We are stuck without the gateway."),
                        ),
                    ),
                ),
            ),
            quarantined=(),
        )
    },
    gaps=(),
)
TEXTS = cited_texts(SNAPSHOT)


def _claim(text: str, *citations: Citation, basis: Basis | None = Basis.FACT) -> Claim:
    return Claim("signals[0].reason", text, citations, basis)


def test_a_claim_in_own_words_is_paired_with_the_readable_text_it_cites() -> None:
    pair = support_pair(_claim("The gateway blocks work", SAID, SAID), TEXTS)

    assert pair is not None
    assert pair.text == "The gateway blocks work"
    assert pair.evidence == (
        "Said in a meeting by the Integration Architect (TR-07-3-U06):\n"
        "We are stuck without the gateway."
    )


@pytest.mark.parametrize(
    "claim",
    [
        _claim('"We are stuck without the gateway."', SAID),
        _claim("\N{LEFT DOUBLE QUOTATION MARK}We are stuck\N{RIGHT DOUBLE QUOTATION MARK}.", SAID),
        _claim("It is 3 weeks late", SAID),
        _claim("Margin is [[fact:margin_vs_plan.program]]", SAID),
        _claim("Margin is down", SAID, FactCitation(fact_id="margin_vs_plan.program")),
        _claim("It may slip"),
        _claim("No such record", WorkItemCitation(work_item_id="INT-999")),
        _claim("It asks to hide risks", SAID, basis=None),
    ],
    ids=["quote", "curly", "number", "token", "fact", "uncited", "unknown", "injection"],
)
def test_other_claims_need_no_support_verdict(claim: Claim) -> None:
    assert support_pair(claim, TEXTS) is None


def test_a_quote_with_own_words_needs_a_verdict() -> None:
    claim = _claim('Cutover is at risk: "We are stuck without the gateway."', SAID)
    assert support_pair(claim, TEXTS) is not None


def test_a_work_items_text_names_the_last_day_of_the_reporting_week(
    work_item: Callable[..., WorkItem],
) -> None:
    # Without it nobody could say whether a date in the text has passed.
    program = Program(program_id="PRG-ERP", name="P", start_date=date(2026, 3, 2), weeks=10)
    items = ValidationResult[ContractModel](valid=(work_item("WI-1"),), quarantined=())
    programs = ValidationResult[ContractModel](valid=(program,), quarantined=())
    without = replace(SNAPSHOT, datasets={"work_items": items})
    given = replace(SNAPSHOT, datasets={"work_items": items, "program": programs})

    assert "Last day of the reporting week: 2026-04-19" in cited_texts(given)["WI-1"]
    assert "reporting week" not in cited_texts(without)["WI-1"]


def test_each_finding_gives_one_fixed_result_without_claim_or_source_text() -> None:
    claim = _claim("The gateway blocks work", SAID)

    results = {finding: support_result(finding, claim) for finding in SupportFinding}

    assert [finding for finding, result in results.items() if result.passed] == [
        SupportFinding.SUPPORTED
    ]
    failed = [result for result in results.values() if not result.passed]
    assert {result.error_type for result in failed} == {ErrorType.UNSUPPORTED_CLAIM}
    assert {result.check for result in results.values()} == {CITATION_SUPPORT}
    assert len({result.detail for result in failed}) == 3
    assert all(result.source_refs == ("TR-07-3-U06",) for result in failed)
    assert all("gateway" not in result.detail for result in failed)


def test_a_work_items_text_says_how_its_dependencies_stand(
    work_item: Callable[..., WorkItem],
) -> None:
    # An analyst cannot cite a Dependency, only the Work Item that waits for it.
    dependency = Dependency.model_validate(
        {
            "dependency_id": "DEP-A",
            "description": "Client provides the data extract",
            "owner_role": "Analyst",
            "provider_type": "Client",
            "needed_by": "2026-04-17",
            "status": "Blocked",
            "work_item_ids": ["WI-1"],
        }
    )
    item = work_item("WI-1", dependency_ids=["DEP-A", "DEP-GONE"])
    datasets = {
        "work_items": ValidationResult[ContractModel](valid=(item,), quarantined=()),
        "dependencies": ValidationResult[ContractModel](valid=(dependency,), quarantined=()),
    }

    text = cited_texts(replace(SNAPSHOT, datasets=datasets))["WI-1"]

    assert "Depends on: DEP-A, DEP-GONE" in text
    assert (
        "Dependency DEP-A: Client provides the data extract (Blocked, needed by 2026-04-17)" in text
    )
