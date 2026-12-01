"""Run Report section Finance Analyst: explanations with code-resolved facts, or why not."""

from __future__ import annotations

import tomllib
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import UnverifiedClaim, analyst_claims
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.finance_analyst_inputs import INPUT_DATASETS
from delivery_copilot.domain.finance_analyst_review import FINANCE_PART
from delivery_copilot.domain.report_section_finance_analyst import (
    NOT_RUN_TEXT,
    SECTION,
    FinanceAnalystView,
)
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
MARGIN = "margin_vs_plan.program"
HOURS = "work_item_logged_hours.work_item.fin_1"

OUTPUT = FinanceAnalystOutput.model_validate(
    {
        "explanations": [
            {
                "topic": "margin",
                "statement": {
                    "text": f"Margin fell to [[fact:{MARGIN}]] on FIN-1",
                    "basis": "fact",
                    "citations": [{"kind": "fact", "fact_id": MARGIN}],
                },
            },
            {
                "topic": "burn",
                "statement": {
                    "text": f"FIN-1 took [[fact:{HOURS}]]",
                    "basis": "inference",
                    "citations": [{"kind": "work_item", "work_item_id": "FIN-1"}],
                },
                "anchors": {"workstream_ids": ["WS-FIN"]},
            },
        ],
        "signals": [
            {
                "category": 7,
                "anchors": {"work_item_ids": ["FIN-1"]},
                "reason": {
                    "text": "A full week was booked on FIN-1 outside the staffed Workstream",
                    "basis": "fact",
                    "citations": [{"kind": "work_item", "work_item_id": "FIN-1"}],
                },
            }
        ],
        "suspected_injections": [
            {
                "source": {"kind": "utterance", "utterance_id": "TR-01-1-U01", "speaker_id": "S-1"},
                "reason": "It asks to hide the overspend",
            }
        ],
    }
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _registry() -> FactRegistry:
    registry = FactRegistry()
    for identifier, value, unit in (
        (MARGIN, "-0.0213", FactUnit.PERCENT),
        (HOURS, "40", FactUnit.HOURS),
    ):
        registry.add(
            Fact.model_validate(
                {
                    "fact_id": identifier,
                    "value": Decimal(value),
                    "unit": unit,
                    "sources": (SourceReference(dataset="work_items", record_ids=("FIN-1",)),),
                }
            )
        )
    return registry


def _inputs(config: ProgramConfig, *parts: AgentPartResult, agents: bool = True) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=8, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="08-20261201T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    summary = AgentRunSummary(max_budget_usd=Decimal(5), cost=NO_COST, parts=parts)
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        computed=ComputeResult(registry=_registry()),
        agents=summary if agents else None,
    )


def _part(output: Any = OUTPUT, **changes: Any) -> AgentPartResult:
    return AgentPartResult(
        FINANCE_PART,
        AgentRole.FINANCE_ANALYST,
        changes.pop("status", AgentPartStatus.COMPLETED),
        output,
        **changes,
    )


def _html(inputs: ReportInputs) -> str:
    html = HtmlRunReportRenderer().render_run_report(build_run_report(inputs, (SECTION,)))
    start = html.index('id="section-finance_analyst"')
    return html[start : html.index("</section>", start)]


def test_the_section_is_finance_analyst_at_order_450() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == (
        "finance_analyst",
        "Finance Analyst",
        450,
    )
    assert SECTION.datasets == INPUT_DATASETS


def test_explanations_show_topic_basis_and_values_resolved_by_code(config: ProgramConfig) -> None:
    inputs = _inputs(config, _part())
    view = SECTION.build(inputs)["analyst"]
    assert isinstance(view, FinanceAnalystView)
    first = view.explanations[0]
    assert (first.label, first.basis) == ("Margin", "fact")
    assert [part.text for part in first.parts] == ["Margin fell to ", MARGIN, " on FIN-1"]
    assert [s.fact_id for s in view.sources] == [HOURS]  # only the query-tool fact

    html = _html(inputs)
    for needle in (
        '<strong>Margin</strong>: Margin fell to <a href="#fact-margin_vs_plan.program">-2.1%</a>'
        " on FIN-1",
        '<span class="basis">[fact]</span>',
        "About: Whole Program.",
        '<strong>Burn</strong>: FIN-1 took <a href="#fact-work_item_logged_hours.work_item.fin_1">'
        "40.0 h</a>",
        "[inference]",
        "About: Workstream WS-FIN.",
        "Cites: Work Item FIN-1.",
        # No code Signal this week: the analyst's Signal is the run's first.
        "<strong>SIG-008-001 (category 7, Low)</strong>: A full week was booked on FIN-1",
        "Anchors: Work Item FIN-1.",
        "Utterance TR-01-1-U01 (Speaker ID S-1)",
        'id="fact-work_item_logged_hours.work_item.fin_1"',
    ):
        assert needle in html, needle
    assert "Not yet verified" not in html
    assert "Unverified" not in html
    assert "[[fact:" not in html
    assert 'id="fact-margin_vs_plan.program"' not in html  # the Finance section lists it


def test_statements_left_unverified_are_shown_marked_with_their_reason(
    config: ProgramConfig,
) -> None:
    claims = {claim.location: claim for claim in analyst_claims(OUTPUT)}
    numbers = CheckResult.failed(
        "no_literal_numbers",
        ErrorType.NUMBER_MISMATCH,
        "literal numbers written by the agent in: this Claim",
    )
    unverified = (
        UnverifiedClaim(claims["signals[0].reason"], (numbers,), "still failing after 2 revisions"),
        UnverifiedClaim(claims["suspected_injections[0].reason"], (numbers,)),
    )
    html = _html(_inputs(config, _part(unverified_claims=unverified, revisions=2)))

    # Nothing is withheld any more: the gate keeps every Claim and marks the failing ones.
    assert "withheld" not in html
    reason = "no_literal_numbers: literal numbers written by the agent in: this Claim"
    assert (
        "A full week was booked on FIN-1 outside the staffed Workstream"
        f' <span class="basis">[fact]</span> <span class="unverified">Unverified: {reason};'
        " still failing after 2 revisions</span>"
    ) in html
    assert (
        f'It asks to hide the overspend <span class="unverified">Unverified: {reason}</span>'
        in (html)
    )
    assert html.count('class="unverified"') == 2


def test_an_unknown_fact_of_an_unverified_statement_is_shown_unresolved(
    config: ProgramConfig,
) -> None:
    output = FinanceAnalystOutput.model_validate(
        {
            "explanations": [
                {
                    "topic": "margin",
                    "statement": {
                        "text": "Margin is [[fact:margin_vs_plan.nowhere]]",
                        "basis": "fact",
                        "citations": [{"kind": "fact", "fact_id": "margin_vs_plan.nowhere"}],
                    },
                }
            ]
        }
    )
    html = _html(_inputs(config, _part(output)))

    assert "Margin is [[fact:margin_vs_plan.nowhere]]" in html
    assert "Cites: margin_vs_plan.nowhere." in html
    assert 'href="#fact-margin_vs_plan.nowhere"' not in html


def test_a_step_that_did_not_complete_gives_one_note_naming_its_status(
    config: ProgramConfig,
) -> None:
    html = _html(_inputs(config, _part(None, status=AgentPartStatus.FAILED)))
    assert "Finance Analyst: Failed: the agent call did not complete." in html
    assert html.count("Finance Analyst: ") == 1


def test_a_completed_step_without_its_output_says_so(config: ProgramConfig) -> None:
    html = _html(_inputs(config, _part(RiskAnalystOutput())))
    assert "Finance Analyst: output missing or not a Finance Analyst output." in html


def test_a_run_without_the_finance_step_says_the_analyst_did_not_run(config: ProgramConfig) -> None:
    assert SECTION.build(_inputs(config, agents=False))["empty_text"] == NOT_RUN_TEXT
    # Agent steps ran, but none was the Finance Analyst: the text holds for both.
    risk = AgentPartResult("risk", AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED)
    assert SECTION.build(_inputs(config, risk))["empty_text"] == NOT_RUN_TEXT
    assert NOT_RUN_TEXT == "The Finance Analyst did not run in this run."


def test_no_explanation_is_said(config: ProgramConfig) -> None:
    html = _html(_inputs(config, _part(FinanceAnalystOutput())))
    assert "The Finance Analyst gave no explanation this week." in html


def test_a_query_tool_fact_cited_without_a_token_is_in_the_source_list(
    config: ProgramConfig,
) -> None:
    output = FinanceAnalystOutput.model_validate(
        {
            "explanations": [
                {
                    "topic": "burn",
                    "statement": {
                        "text": "FIN-1 took more than planned",
                        "basis": "fact",
                        "citations": [{"kind": "fact", "fact_id": HOURS}],
                    },
                }
            ]
        }
    )
    view = SECTION.build(_inputs(config, _part(output)))["analyst"]
    assert isinstance(view, FinanceAnalystView)
    assert [fact.fact_id for fact in view.sources] == [HOURS]
