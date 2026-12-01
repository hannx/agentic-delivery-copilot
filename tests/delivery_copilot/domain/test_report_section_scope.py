"""Run Report section: Scope Creep and CR Candidates proposed by the Scope Analyst (FR-16)."""

from __future__ import annotations

import tomllib
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.boundary import validate_records
from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.signals import FactCitation, Signal, WorkItemCitation
from delivery_contracts.source import DATASET_MODELS
from delivery_contracts.work_items import WorkItem
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import UnverifiedClaim, analyst_claims
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.raid_assessment import RISK_PART
from delivery_copilot.domain.report_section_scope import (
    DM_DECIDES_TEXT,
    SECTION,
    citation_label,
)
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.scope_assessment import SCOPE_PART
from delivery_copilot.domain.tracing import RunCost, Usage
from delivery_copilot.domain.untrusted_text import mark_untrusted

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
WEEK = 6
REOPENED = {"kind": "work_item", "work_item_id": "R-1"}
OTHER = {"kind": "work_item", "work_item_id": "A-2"}
SAID = {"kind": "utterance", "utterance_id": "TR-06-1-U02", "speaker_id": "SPK-01"}

WorkItemFactory = Callable[..., WorkItem]


def _at_ten(day: date) -> str:
    return datetime(day.year, day.month, day.day, 10, tzinfo=UTC).isoformat()


def _statement(text: str, basis: str, *citations: dict[str, str]) -> dict[str, Any]:
    return {"text": text, "basis": basis, "citations": list(citations)}


SCOPE_OUTPUT = ScopeAnalystOutput.model_validate(
    {
        "cr_candidates": [
            {
                "source_type": "Transcript phrase",
                "description": _statement("One more screen called a quick fix", "fact", SAID),
            },
            {
                "source_type": "Contradiction",
                "description": _statement("Said extra, recorded as core", "inference", SAID, OTHER),
            },
        ],
        "reopened_judgements": [
            {
                "work_item_id": "R-1",
                "verdict": "outside",
                "reason": _statement(
                    "Three new reports are not in its criteria", "fact", SAID, REOPENED
                ),
            },
            {
                "work_item_id": "X-9",
                "verdict": "outside",
                "reason": _statement(
                    "Judged anyway", "hypothesis", {"kind": "work_item", "work_item_id": "X-9"}
                ),
            },
        ],
        "signals": [
            {
                "category": 4,
                "anchors": {"work_item_ids": ["A-2"]},
                "reason": _statement("Scope grows on A-2", "fact", OTHER),
            }
        ],
        "suspected_injections": [{"source": SAID, "reason": "Asks to skip the checks"}],
    }
)
CODE_SIGNALS = tuple(
    Signal(
        signal_id=f"SIG-006-{ordinal:03d}",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=("A-1",)),
        citations=(WorkItemCitation(work_item_id="A-1"),),
        week=WEEK,
        level=RiskLevel.LOW,
        description="A data defect",
    )
    for ordinal in (1, 2, 3)
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _snapshot(work_item: WorkItemFactory) -> WeekSnapshot:
    reopened = work_item(
        "R-1",
        title=mark_untrusted("Deliver the report pack"),
        status_history=[
            {"status": "Done", "changed_at": _at_ten(date(2026, 2, 27))},
            {"status": "Reopened", "changed_at": _at_ten(date(2026, 3, 10))},
        ],
    )
    raw: dict[str, list[Any]] = {
        "program": [
            {"program_id": "PRG-ERP", "name": "ERP", "start_date": "2026-02-02", "weeks": 20}
        ],
        "work_items": [reopened.model_dump(mode="json")],
    }
    datasets: dict[str, Any] = {
        name: validate_records(DATASET_MODELS[name], records, source=name)
        for name, records in raw.items()
    }
    return WeekSnapshot(program_id="PRG-ERP", week=WEEK, datasets=datasets, gaps=())


def _inputs(
    config: ProgramConfig, work_item: WorkItemFactory, *parts: AgentPartResult
) -> ReportInputs:
    snapshot = _snapshot(work_item)
    record = RunRecord.from_snapshot(
        run_id="06-20261201T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    agents = (
        AgentRunSummary(max_budget_usd=Decimal(5), cost=NO_COST, parts=parts) if parts else None
    )
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        computed=ComputeResult(signals=CODE_SIGNALS),
        agents=agents,
    )


def _scope(output: ScopeAnalystOutput = SCOPE_OUTPUT) -> AgentPartResult:
    return AgentPartResult(SCOPE_PART, AgentRole.SCOPE_ANALYST, AgentPartStatus.COMPLETED, output)


def _html(inputs: ReportInputs) -> str:
    html = HtmlRunReportRenderer().render_run_report(build_run_report(inputs, (SECTION,)))
    start = html.index('id="section-scope"')
    return html[start : html.index("</section>", start)]


def test_the_section_is_scope_creep_and_cr_candidates_at_660() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == (
        "scope",
        "Scope Creep and CR Candidates",
        660,
    )


def test_a_code_only_run_shows_nothing(config: ProgramConfig, work_item: WorkItemFactory) -> None:
    inputs = _inputs(config, work_item)
    data = dict(SECTION.build(inputs))

    assert (data["view"], data["note"]) == (None, None)
    html = _html(inputs)
    assert "Scope Analyst" not in html
    assert "<li>" not in html


def test_each_cr_candidate_shows_its_id_source_type_basis_and_citations(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    html = _html(_inputs(config, work_item, _scope()))

    # Code Signals end at 003: the reopened CR Candidate first, then the analyst's proposals.
    for needle in (
        "CR Candidates proposed by the Scope Analyst",
        DM_DECIDES_TEXT,
        "<strong>SIG-006-004</strong> (Reopened Work Item)",
        "Three new reports are not in its criteria",
        "[fact]",
        "Citations: Utterance TR-06-1-U02 (Speaker ID SPK-01), Work Item R-1.",
        # Its anchors come from its Citations, the reopened Work Item leading.
        "Signal level Medium. Anchors: Work Item R-1, Utterance TR-06-1-U02.",
        "<strong>SIG-006-005</strong> (Transcript phrase)",
        "Citations: Utterance TR-06-1-U02 (Speaker ID SPK-01).",
        "<strong>SIG-006-006</strong> (Contradiction)",
        "[inference]",
        "Citations: Utterance TR-06-1-U02 (Speaker ID SPK-01), Work Item A-2.",
        "Judgements ignored: not a reopened Work Item",
        "<strong>X-9</strong>",
        # The analyst's own Signal is numbered after the CR Candidates.
        "Signals proposed by the Scope Analyst",
        '<strong>SIG-006-007 (Medium)</strong>: Scope grows on A-2 <span class="basis">[fact]'
        "</span>\nCitations: Work Item A-2.",
        "Suspected injections reported by the Scope Analyst",
        "Asks to skip the checks",
    ):
        assert needle in html, needle
    assert "Not yet verified" not in html


def test_the_page_never_calls_a_cr_candidate_a_change_request(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    html = _html(_inputs(config, work_item, _scope()))

    assert DM_DECIDES_TEXT in html
    assert "DM" in DM_DECIDES_TEXT
    assert "Change Request" not in html.replace(DM_DECIDES_TEXT, "")
    assert "change request" not in html.lower().replace(DM_DECIDES_TEXT.lower(), "")


def test_a_reopened_work_item_judged_within_scope_is_listed_not_proposed(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    output = ScopeAnalystOutput.model_validate(
        {
            "reopened_judgements": [
                {
                    "work_item_id": "R-1",
                    "verdict": "within",
                    "reason": _statement("The criteria already ask for it", "fact", REOPENED),
                }
            ]
        }
    )
    html = _html(_inputs(config, work_item, _scope(output)))

    assert "Reopened Work Items judged within scope" in html
    assert "<strong>R-1</strong>" in html
    assert "The Scope Analyst proposed no CR Candidate this week." in html
    assert "SIG-006-004" not in html


def test_ids_follow_the_risk_analysts_risks_and_signals_when_it_completed(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    risk_output = RiskAnalystOutput.model_validate(
        {
            "raid_entries": [
                {
                    "raid_type": "Issue",
                    "description": _statement("Already late", "fact", OTHER),
                    "anchors": {"work_item_ids": ["A-2"]},
                },
                {
                    "raid_type": "Risk",
                    "description": _statement("May slip", "fact", OTHER),
                    "anchors": {"work_item_ids": ["A-2"]},
                    "likelihood": {
                        "low": 3,
                        "anchors": ["L3"],
                        "reason": _statement("Slow", "inference"),
                    },
                    "impact": {
                        "low": 2,
                        "anchors": ["I2"],
                        "reason": _statement("Small", "inference"),
                    },
                },
            ],
            "signals": [
                {
                    "category": 5,
                    "anchors": {"work_item_ids": ["A-2"]},
                    "reason": _statement("Contradicted", "fact", OTHER),
                }
            ],
        }
    )
    risk = AgentPartResult(
        RISK_PART, AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED, risk_output
    )
    html = _html(_inputs(config, work_item, risk, _scope()))

    # Code Signals 001-003, the Risk 004, the Risk Analyst's Signal 005: CR Candidates from 006.
    assert "<strong>SIG-006-006</strong> (Reopened Work Item)" in html
    assert "<strong>SIG-006-008</strong> (Contradiction)" in html


@pytest.mark.parametrize(
    "status",
    [AgentPartStatus.FAILED, AgentPartStatus.NOT_RUN, AgentPartStatus.STOPPED_AT_CAP],
)
def test_an_incomplete_step_shows_one_note_naming_its_status(
    config: ProgramConfig, work_item: WorkItemFactory, status: AgentPartStatus
) -> None:
    part = AgentPartResult(SCOPE_PART, AgentRole.SCOPE_ANALYST, status)
    inputs = _inputs(config, work_item, part)
    data = dict(SECTION.build(inputs))

    assert data["view"] is None
    assert data["note"] == f"Scope Analyst: {part.status_text}. No CR Candidate is proposed."
    html = _html(inputs)
    assert html.count("Scope Analyst: ") == 1


def test_a_completed_step_without_a_scope_output_gets_a_note(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    part = AgentPartResult(SCOPE_PART, AgentRole.SCOPE_ANALYST, AgentPartStatus.COMPLETED)
    data = dict(SECTION.build(_inputs(config, work_item, part)))

    assert data["view"] is None
    assert "output missing or not a Scope Analyst output" in str(data["note"])


def test_a_fact_citation_is_labelled_by_its_fact_id() -> None:
    assert citation_label(FactCitation(fact_id="budget.program")) == "Fact budget.program"


def test_a_risk_step_without_its_output_does_not_move_the_ids(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    risk = AgentPartResult(RISK_PART, AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED)
    html = _html(_inputs(config, work_item, risk, _scope()))

    assert "<strong>SIG-006-004</strong> (Reopened Work Item)" in html


def test_without_the_program_every_judgement_is_ignored(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    inputs = _inputs(config, work_item, _scope())
    datasets = {k: v for k, v in inputs.snapshot.datasets.items() if k != "program"}
    inputs = replace(inputs, snapshot=replace(inputs.snapshot, datasets=datasets))
    html = _html(inputs)

    assert "(Reopened Work Item)" not in html
    assert "<strong>R-1</strong>" in html  # listed as ignored
    assert "<strong>SIG-006-004</strong> (Transcript phrase)" in html


def test_a_reopened_work_item_the_analyst_did_not_judge_is_listed(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    html = _html(_inputs(config, work_item, _scope(ScopeAnalystOutput())))

    assert "<h3>Reopened Work Items the Scope Analyst did not judge</h3>\n<p>R-1</p>" in html
    assert "did not judge" not in _html(_inputs(config, work_item, _scope()))


def test_a_cr_candidate_reason_left_unverified_is_marked(
    config: ProgramConfig, work_item: WorkItemFactory
) -> None:
    claims = {claim.location: claim for claim in analyst_claims(SCOPE_OUTPUT)}
    failed = CheckResult.failed("quotes_match", ErrorType.WRONG_CITATION, "a quote is not found")
    part = replace(
        _scope(),
        unverified_claims=(UnverifiedClaim(claims["cr_candidates[0].description"], (failed,)),),
    )

    html = _html(_inputs(config, work_item, part))

    assert '<span class="unverified">Unverified: quotes_match: a quote is not found</span>' in html
    assert html.count('class="unverified"') == 1
