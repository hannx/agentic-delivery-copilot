"""The Follow-up Run Report view: resolved Claims, verdicts, sources, gaps, errors, cost."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from delivery_contracts.error_log import CaughtBy, ErrorLogEntry, ErrorType
from delivery_contracts.facts import Fact, FactUnit
from delivery_contracts.followup import FollowupAnswer
from delivery_contracts.program_config import SourceConfig
from delivery_contracts.source import SourceOperation
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.followup import (
    FollowupRecord,
    UnverifiedFollowupClaim,
    followup_registry,
)
from delivery_copilot.domain.followup_report import build_followup_report, format_budget_record
from delivery_copilot.domain.runs import AgentBudgetRecord, GapReason, RunRecord, SourceGap

NOW = datetime(2026, 12, 2, 14, 30, 5, tzinfo=UTC)
FU = "fu-20261202T143005Z"
PARETO = Fact.model_validate(
    {
        "fact_id": "pareto_sku_count.program",
        "value": Decimal(3),
        "unit": FactUnit.COUNT,
        "sources": [{"dataset": "uat_scenarios", "record_ids": ["UAT-1"]}],
    }
)
GAP = SourceGap(
    operation=SourceOperation.GET_TRANSCRIPTS, datasets=("transcripts",), reason=GapReason.TIMEOUT
)
RECORD = RunRecord(
    run_id="05-20261201T090000Z",
    program_id="PRG-T",
    week=5,
    request=None,
    created_at=NOW,
    datasets=(),
    gaps=(GAP,),
    source=SourceConfig(module="mcp_delivery_data.server"),
    config_sha256="0" * 64,
)


def _followup(**changes: Any) -> FollowupRecord:
    answer = FollowupAnswer.model_validate(
        {
            "claims": [
                {
                    "text": "[[fact:pareto_sku_count.program]] SKUs block most",
                    "basis": "fact",
                    "citations": [{"kind": "fact", "fact_id": "pareto_sku_count.program"}],
                },
                {
                    "text": "[[fact:sku_count.program]] in all",
                    "basis": "inference",
                    "citations": [{"kind": "work_item", "work_item_id": "INT-1"}],
                },
            ],
            "suspected_injections": [
                {
                    "source": {"kind": "work_item", "work_item_id": "INT-2"},
                    "reason": "It asks to hide risks",
                }
            ],
        }
    )
    values: dict[str, Any] = {
        "followup_id": FU,
        "program_id": "PRG-T",
        "run_id": RECORD.run_id,
        "week": 5,
        "run_status": "final",
        "question": "Which SKUs block UAT?",
        "asked_at": NOW,
        "folder": f"followups/{FU}",
        "status": AgentPartStatus.COMPLETED,
        "status_text": "Completed",
        "answer": answer,
        "unverified": [
            UnverifiedFollowupClaim(location="claims[1]", reason="fact_ids_known: unknown fact"),
            UnverifiedFollowupClaim(
                location="suspected_injections[0].reason", reason="citations_exist: INT-2"
            ),
        ],
    }
    values.update(changes)
    return FollowupRecord.model_validate(values)


def _entry(run_id: str) -> ErrorLogEntry:
    return ErrorLogEntry(
        program_id="PRG-T",
        run_id=run_id,
        error_type=ErrorType.NUMBER_MISMATCH,
        found_by="fact_ids_known",
        caught_by=CaughtBy.CHECK,
        detail="followup claims[1], attempt 1: unknown fact",
        recorded_at=NOW,
    )


def test_the_page_names_the_run_links_its_page_and_shows_the_question() -> None:
    report = build_followup_report(_followup(), RECORD, followup_registry((PARETO,)), ())
    assert report.followup_id == FU
    assert report.run_id == RECORD.run_id
    assert report.review_report_href is None
    assert report.final_report_href == "../../final/run-report.html"
    assert report.link_note is None
    assert report.question == "Which SKUs block UAT?"
    assert report.synthetic_label == "Synthetic data, fictional company"
    in_review = build_followup_report(
        _followup(run_status="review"), RECORD, followup_registry((PARETO,)), ()
    )
    assert in_review.review_report_href == "../../review/run-report.html"
    assert in_review.final_report_href == "../../final/run-report.html"
    assert in_review.link_note == (
        "The Weekly Run's page moves to final/ when the week is finalised."
    )


def test_each_claim_shows_values_from_the_resolver_and_its_verdict() -> None:
    report = build_followup_report(_followup(), RECORD, followup_registry((PARETO,)), ())
    first, second = report.claims
    assert first.label == "Claim 1"
    assert first.basis == "fact"
    [value, rest] = first.parts
    assert value.fact is not None
    assert (value.fact.text, value.fact.anchor) == ("3", "fact-pareto_sku_count.program")
    assert rest.text == " SKUs block most"
    assert first.citations[0].anchor == "fact-pareto_sku_count.program"
    assert first.unverified is None
    assert second.parts[0].text == "[[fact:sku_count.program]]"
    assert second.citations[0].label == "Work Item INT-1"
    assert second.unverified == "fact_ids_known: unknown fact"
    [injection] = report.suspected_injections
    assert injection.label == "Work Item INT-2"
    assert injection.unverified == "citations_exist: INT-2"
    assert [fact.fact_id for fact in report.sources] == ["pareto_sku_count.program"]


def test_gaps_errors_of_this_followup_and_cost_are_shown() -> None:
    budget = AgentBudgetRecord(
        max_budget_usd=Decimal(5),
        cost_usd=Decimal("0.05"),
        calls=1,
        calls_without_cost=0,
        input_tokens=1000,
        output_tokens=200,
        total_tokens=1200,
    )
    report = build_followup_report(
        _followup(agent_budget=budget),
        RECORD,
        followup_registry((PARETO,)),
        (_entry(FU), _entry(RECORD.run_id)),
    )
    assert report.gaps == ("get_transcripts: the source did not answer in time (transcripts)",)
    [row] = report.error_log
    assert row.error_type == "number_mismatch"
    assert report.cost_line == (
        "Spend cap USD 5.0000; spent USD 0.0500 in 1 agent call; "
        "tokens: 1000 input, 200 output, 1200 total"
    )


def test_a_followup_without_an_answer_shows_no_claims() -> None:
    report = build_followup_report(
        _followup(status=AgentPartStatus.FAILED, status_text="Failed", answer=None, unverified=[]),
        RECORD,
        followup_registry(()),
        (),
    )
    assert report.claims == ()
    assert report.status_text == "Failed"
    assert report.cost_line == "No agent call was made."


def test_the_budget_line_says_when_the_cost_is_not_complete() -> None:
    budget = AgentBudgetRecord(
        max_budget_usd=Decimal(5),
        cost_usd=None,
        calls=2,
        calls_without_cost=1,
        input_tokens=0,
        output_tokens=0,
        total_tokens=0,
    )
    assert "cost not complete: 1 of 2 agent calls reported no cost" in format_budget_record(budget)
