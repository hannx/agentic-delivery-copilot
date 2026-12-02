"""The Follow-up Run Report page: offline, escaped, every figure linked (Story 6.2, FR-17)."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.facts import FactAudience, FactUnit, SourceReference
from delivery_copilot.adapters.followup_report_html import HtmlFollowupReportRenderer
from delivery_copilot.domain.errors import RunReportTemplateError
from delivery_copilot.domain.facts import ResolvedFact
from delivery_copilot.domain.followup_report import FollowupClaimRow, FollowupReport
from delivery_copilot.domain.report_section_error_log import ErrorLogRow
from delivery_copilot.domain.report_section_finance_analyst import CitationView, ProsePart

NOW = datetime(2026, 12, 2, 14, 30, 5, tzinfo=UTC)
FACT = ResolvedFact(
    fact_id="pareto_sku_count.program",
    value=Decimal(3),
    text="3",
    unit=FactUnit.COUNT,
    audience=FactAudience.CLIENT_SAFE,
    sources=(SourceReference(dataset="uat_scenarios", record_ids=("UAT-1",)),),
    derived_from=(),
)


def _report(**changes: object) -> FollowupReport:
    values: dict[str, object] = {
        "followup_id": "fu-20261202T143005Z",
        "program_id": "PRG-T",
        "week": 5,
        "run_id": "05-20261201T090000Z",
        "run_status": "final",
        "review_report_href": None,
        "final_report_href": "../../final/run-report.html",
        "link_note": None,
        "asked_at": NOW.isoformat(),
        "question": "Which SKUs <script>alert(1)</script> block?",
        "status_text": "Completed",
        "detail": None,
        "claims": (
            FollowupClaimRow(
                label="Claim 1",
                basis="fact",
                parts=(ProsePart(text=FACT.fact_id, fact=FACT), ProsePart(text=" SKUs block")),
                citations=(
                    CitationView(
                        label="fact pareto_sku_count.program",
                        anchor=FACT.anchor,
                        fact_id=FACT.fact_id,
                    ),
                ),
            ),
            FollowupClaimRow(
                label="Claim 2",
                basis="inference",
                parts=(ProsePart(text="INT-1 waits on <b>7</b>"),),
                citations=(CitationView(label="Work Item INT-1"),),
                unverified="no_literal_numbers: a number",
            ),
        ),
        "suspected_injections": (),
        "sources": (FACT,),
        "gaps": ("get_transcripts: the source did not answer in time (transcripts)",),
        "error_log": (
            ErrorLogRow(
                error_type="number_mismatch",
                found_by="no_literal_numbers",
                caught_by="check",
                source_refs="-",
                detail="followup claims[1], attempt 3: a number",
            ),
        ),
        "cost_line": "Spend cap USD 5.0000; spent USD 0.0500 in 1 agent call",
    }
    values.update(changes)
    return FollowupReport(**values)  # type: ignore[arg-type]  # values built per test


def test_the_page_is_offline_labelled_and_links_the_weekly_run() -> None:
    html = HtmlFollowupReportRenderer().render_followup_report(_report())
    assert "Synthetic data, fictional company" in html
    assert "For the DM only" in html
    assert '<a href="../../final/run-report.html">final page</a>' in html
    assert "review/run-report.html" not in html
    assert "moves to final/" not in html


def test_a_followup_asked_in_review_links_both_pages_with_the_note() -> None:
    html = HtmlFollowupReportRenderer().render_followup_report(
        _report(
            run_status="review",
            review_report_href="../../review/run-report.html",
            link_note="The Weekly Run's page moves to final/ when the week is finalised.",
        )
    )
    assert '<a href="../../review/run-report.html">page in review</a>' in html
    assert '<a href="../../final/run-report.html">final page</a>' in html
    assert "page moves to final/ when the week is finalised." in html
    assert not re.search(r"(?:src|href)=\"https?://", html)
    assert "default-src 'none'" in html


def test_every_figure_links_to_its_source_and_unverified_claims_say_why() -> None:
    html = HtmlFollowupReportRenderer().render_followup_report(_report())
    assert '<a href="#fact-pareto_sku_count.program">3</a> SKUs block' in html
    assert '<li id="fact-pareto_sku_count.program">' in html
    assert "From: uat_scenarios [UAT-1]." in html
    assert "Unverified: no_literal_numbers: a number" in html
    assert "get_transcripts: the source did not answer in time" in html
    assert "followup claims[1], attempt 3: a number" in html
    assert "Spend cap USD 5.0000" in html


def test_question_and_claim_text_are_escaped() -> None:
    html = HtmlFollowupReportRenderer().render_followup_report(_report())
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "<b>7</b>" not in html


def test_a_followup_without_claims_says_there_is_no_answer() -> None:
    html = HtmlFollowupReportRenderer().render_followup_report(
        _report(claims=(), sources=(), status_text="Failed", detail="exit code 1", error_log=())
    )
    assert "No answer: the Follow-up&#39;s agent call did not complete. Failed." in html
    assert "reason reported: exit code 1" in html
    assert "No check failed in this Follow-up." in html


def test_a_missing_template_is_a_template_error(tmp_path: Path) -> None:
    with pytest.raises(RunReportTemplateError, match="Follow-up page"):
        HtmlFollowupReportRenderer(tmp_path).render_followup_report(_report())
