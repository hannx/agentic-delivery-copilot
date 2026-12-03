"""The cover message reads the drafted slide's facts, statuses, decisions and asks (5.4)."""

from __future__ import annotations

import json
from dataclasses import replace
from decimal import Decimal
from typing import Any

from sample_pack_draft import sample_inputs
from sample_steerco_pack import sample_pack, sample_registry

from delivery_contracts.facts import Fact, FactAudience, FactRegistry, FactUnit, SourceReference
from delivery_contracts.steerco_pack import (
    ExecutiveSummary,
    PackClaim,
    RiskRow,
    RiskSection,
    SteercoPack,
)
from delivery_copilot.domain.cover_message_inputs import render_cover_message_inputs
from delivery_copilot.domain.facts import resolve_fact
from delivery_copilot.domain.untrusted_text import is_marked, mark_untrusted

SLIP = "schedule_variance_time.ms_03"


def _document(pack: SteercoPack | None = None, **changes: Any) -> dict[str, Any]:
    inputs = replace(sample_inputs(), **changes)
    rendered: dict[str, Any] = json.loads(
        render_cover_message_inputs(inputs, pack or sample_pack())
    )
    return rendered


def _with_summary(summary: ExecutiveSummary) -> SteercoPack:
    return sample_pack().model_copy(update={"executive_summary": summary})


def test_the_document_names_the_program_and_meeting_date() -> None:
    document = _document()
    assert document["program_name"] == "Synthetic ERP Programme"
    assert document["meeting_date"] == "2026-12-02"


def test_only_the_slides_registered_facts_are_sent_with_their_shown_value() -> None:
    document = _document()
    assert document["facts"] == [{"fact_id": SLIP, "value": "1.5000 weeks", "unit": "weeks"}]


def test_a_slide_fact_that_is_internal_or_unknown_is_not_sent() -> None:
    registry = sample_registry()
    registry.add(
        Fact.model_validate(
            {
                "fact_id": "planned_margin.total",
                "value": Decimal("0.18"),
                "unit": FactUnit.PERCENT,
                "sources": (SourceReference(dataset="contract"),),
            }
        )
    )
    assert resolve_fact(registry, "planned_margin.total").audience is FactAudience.INTERNAL
    summary = ExecutiveSummary(
        title="Margin [[fact:planned_margin.total]] and [[fact:eac.total]]",
        claims=(PackClaim(text=f"Slip [[fact:{SLIP}]] twice [[fact:{SLIP}]]"),),
    )
    document = _document(_with_summary(summary), registry=registry)
    assert [fact["fact_id"] for fact in document["facts"]] == [SLIP]


def test_slide_text_decisions_and_asks_are_marked_untrusted() -> None:
    document = _document()
    summary = document["executive_summary"]
    assert summary["title"] == mark_untrusted(sample_pack().executive_summary.title)
    assert all(is_marked(claim) for claim in summary["claims"])
    assert len(summary["claims"]) == 2
    assert "citations" not in json.dumps(summary)
    first = sample_pack().decisions[0]
    assert document["decisions"][0] == {
        "question": mark_untrusted(first.question.text),
        "approval": mark_untrusted(first.approval),
    }
    assert "deadline" not in json.dumps(document["decisions"])
    assert len(document["decisions"]) == 2
    assert document["risk_asks"] == [
        {"risk_id": "SIG-004-001", "ask": mark_untrusted("Sponsor to escalate with the vendor")}
    ]


def test_the_statuses_are_the_slides_subjects_with_their_effective_values() -> None:
    assert _document()["statuses"] == [
        {"subject_id": "WS-INT", "label": "Integrations", "status": "AMBER"},
        {"subject_id": "WS-FIN", "label": "Finance", "status": "GREEN"},
        {"subject_id": "WS-TST", "label": "Testing", "status": "AMBER"},
    ]


def test_a_dismissed_risks_ask_is_left_out() -> None:
    pack = sample_pack()
    rows = (
        *pack.risks.rows[:1],
        RiskRow(
            risk_id="SIG-005-003",
            description=PackClaim(text="Duplicate supplier records"),
            ask=PackClaim(text="Clean the records"),
        ),
    )
    risks = RiskSection(title=pack.risks.title, rows=rows)
    document = _document(pack.model_copy(update={"risks": risks}))
    assert [ask["risk_id"] for ask in document["risk_asks"]] == ["SIG-004-001"]


def test_an_empty_registry_sends_no_facts() -> None:
    assert _document(registry=FactRegistry())["facts"] == []
