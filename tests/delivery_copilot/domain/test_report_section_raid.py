"""Run Report section RAID: each code-detected category 5 Signal, or why there is none."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.boundary import validate_records
from delivery_contracts.context import Milestone
from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RagStatusProposal, RiskAnalystOutput
from delivery_contracts.signals import FactCitation, Signal, WorkItemCitation
from delivery_contracts.source import SourceOperation
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import UnverifiedClaim, analyst_claims
from delivery_copilot.domain.compute import ComputeFailure, ComputeResult
from delivery_copilot.domain.compute_raid import DATASETS
from delivery_copilot.domain.raid_analyst_view import (
    AnalystRiskRow,
    AnalystView,
    anchor_pairs,
)
from delivery_copilot.domain.raid_assessment import RISK_PART
from delivery_copilot.domain.report_section_raid import NO_SIGNAL_TEXT, SECTION, RaidSignalRow
from delivery_copilot.domain.risk import EvidenceSourceType
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import GapReason, RunRecord, SourceGap, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
DESCRIPTION = (
    "Dependency DEP-01 is Blocked on the critical path (Work Items INT-819) for Milestone "
    "MS-05: Risk Score 20 = likelihood 4 \N{MULTIPLICATION SIGN} impact 5, Critical. "
    "Impact anchor: milestone penalty and bonus at stake, 3.0% of contract value."
)
RAID_SIGNAL = Signal(
    signal_id="SIG-005-001",
    category=SignalCategory.RISK_AND_STATUS,
    anchors=SignalAnchors(
        dependency_ids=("DEP-01",), work_item_ids=("INT-819",), milestone_ids=("MS-05",)
    ),
    citations=(
        WorkItemCitation(work_item_id="INT-819"),
        FactCitation(fact_id="contract_value.program"),
    ),
    week=5,
    level=RiskLevel.CRITICAL,
    description=DESCRIPTION,
)
OVERSPEND_SIGNAL = Signal(
    signal_id="SIG-005-002",
    category=SignalCategory.SYSTEMIC_OVERSPEND,
    anchors=SignalAnchors(workstream_ids=("WS-INT",)),
    citations=(FactCitation(fact_id="burn_vs_plan.workstream.ws_int"),),
    week=5,
    level=RiskLevel.HIGH,
    description="Workstream WS-INT cost burn is more than 15% over plan to date",
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(config: ProgramConfig, computed: ComputeResult) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=5, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="05-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record, snapshot=snapshot, config=config, run_cost=NO_COST, computed=computed
    )


# Any: section data is a mapping of plain values the partial reads by name.
def _data(config: ProgramConfig, computed: ComputeResult) -> dict[str, Any]:
    return dict(SECTION.build(_inputs(config, computed)))


def _html(config: ProgramConfig, computed: ComputeResult) -> str:
    report = build_run_report(_inputs(config, computed), (SECTION,))
    html = HtmlRunReportRenderer().render_run_report(report)
    return html[html.index('id="section-raid"') :]


def test_the_section_is_raid_at_order_500_reading_the_compute_datasets() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order) == ("raid", "RAID", 500)
    assert SECTION.datasets == DATASETS


def test_each_category_5_signal_is_shown_with_anchors_and_evidence_strength(
    config: ProgramConfig,
) -> None:
    data = _data(config, ComputeResult(signals=(RAID_SIGNAL, OVERSPEND_SIGNAL)))
    assert data["note"] is None
    [row] = data["signals"]
    assert isinstance(row, RaidSignalRow)
    assert (row.signal_id, row.level, row.description) == ("SIG-005-001", "Critical", DESCRIPTION)
    assert row.anchors == (
        ("Dependency", "DEP-01"),
        ("Work Item", "INT-819"),
        ("Milestone", "MS-05"),
    )
    assert row.evidence.independent_citations == 2
    assert row.evidence.source_types == (EvidenceSourceType.WORK_ITEM, EvidenceSourceType.FACT)
    assert (row.evidence.corroborating, row.evidence.contradicting) == (2, 0)


def test_without_a_signal_the_section_says_there_is_no_blocked_dependency(
    config: ProgramConfig,
) -> None:
    data = _data(config, ComputeResult(signals=(OVERSPEND_SIGNAL,)))
    assert data["signals"] == ()
    assert data["note"] is None
    assert data["empty_text"] == NO_SIGNAL_TEXT == "No blocked critical-path Dependency this week."


@pytest.mark.parametrize(
    ("failure", "expected"),
    [
        (
            ComputeFailure(
                key="raid",
                status="skipped",
                reason="missing datasets: dependencies",
                missing_datasets=("dependencies",),
            ),
            "Not computed: missing datasets: dependencies",
        ),
        (
            ComputeFailure(key="raid", status="failed", reason="bad data"),
            "Not computed: bad data",
        ),
        (
            ComputeFailure(key="raid", status="signals_failed", reason="bad data"),
            "Signal check not run: bad data",
        ),
    ],
)
def test_a_skipped_or_failed_step_shows_a_note(
    config: ProgramConfig, failure: ComputeFailure, expected: str
) -> None:
    data = _data(config, ComputeResult(failures=(failure,)))
    assert data["note"] == expected
    assert data["signals"] == ()
    html = _html(config, ComputeResult(failures=(failure,)))
    assert expected in html
    assert NO_SIGNAL_TEXT not in html


def test_the_page_shows_the_signal_and_its_evidence(config: ProgramConfig) -> None:
    html = _html(config, ComputeResult(signals=(RAID_SIGNAL,)))
    assert "SIG-005-001" in html
    assert "Critical" in html
    assert "DEP-01" in html
    assert "INT-819" in html
    assert "MS-05" in html
    assert "2 independent Citations (Work Item, fact)" in html
    assert "2 corroborate, 0 contradict" in html
    assert NO_SIGNAL_TEXT not in html


def test_the_page_says_when_there_is_no_signal(config: ProgramConfig) -> None:
    html = _html(config, ComputeResult())
    assert NO_SIGNAL_TEXT in html


# --- the Risk Analyst's work, scored by code (Story 3.5) ---

WORK_ITEM = {"kind": "work_item", "work_item_id": "INT-819"}
UTTERANCE = {"kind": "utterance", "utterance_id": "TR-05-1-U03", "speaker_id": "SPK-02"}
MILESTONE = Milestone(
    milestone_id="MS-05",
    name="Cutover rehearsal",
    baseline_date=date(2026, 5, 8),
    forecast_date=date(2026, 5, 9),
)


def _rated(prefix: str, low: int, high: int | None = None, basis: str = "fact") -> dict[str, Any]:
    values = [low] if high is None else [low, high]
    rating: dict[str, Any] = {
        "low": low,
        "anchors": [f"{prefix}{value}" for value in values],
        "reason": {"text": f"Reason for {prefix}", "basis": basis, "citations": [WORK_ITEM]},
    }
    if high is not None:
        rating |= {"high": high, "settling_evidence": "The provider's confirmed date"}
    return rating


ANALYST_OUTPUT = RiskAnalystOutput.model_validate(
    {
        "raid_entries": [
            {
                "raid_type": "Risk",
                "description": {
                    "text": "The data load may miss the rehearsal",
                    "basis": "inference",
                    "citations": [UTTERANCE],
                },
                "anchors": {"dependency_ids": ["DEP-01"], "milestone_ids": ["MS-05"]},
                "likelihood": _rated("L", 3, 4),
                "impact": _rated("I", 4),
            },
            {
                "raid_type": "Risk",
                "description": {"text": "Cutover cannot happen", "basis": "hypothesis"},
                "anchors": {"milestone_ids": ["MS-05"]},
                "likelihood": _rated("L", 5),
                "impact": _rated("I", 5),
            },
            {
                "raid_type": "Issue",
                "description": {
                    "text": "The extract is late",
                    "basis": "fact",
                    "citations": [WORK_ITEM],
                },
                "anchors": {"work_item_ids": ["INT-819"]},
            },
        ],
        "signals": [
            {
                "category": 5,
                "anchors": {"assumption_ids": ["ASM-01"]},
                "reason": {
                    "text": "Readiness contradicts the Assumption",
                    "basis": "inference",
                    "citations": [WORK_ITEM],
                },
            }
        ],
        "rag_statuses": [
            {
                "subject_type": "Milestone",
                "subject_id": "MS-05",
                "status": "Amber",
                "reason": {
                    "text": "The load is blocked",
                    "basis": "fact",
                    "citations": [WORK_ITEM],
                },
            }
        ],
        "suspected_injections": [
            {"source": UTTERANCE, "reason": "Asks the reader to mark everything Green"}
        ],
    }
)


def _agent_inputs(
    config: ProgramConfig, part: AgentPartResult, signals: tuple[Signal, ...] = (RAID_SIGNAL,)
) -> ReportInputs:
    milestones = validate_records(Milestone, [MILESTONE.model_dump(mode="json")], source="m")
    datasets: dict[str, Any] = {"milestones": milestones}
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=5, datasets=datasets, gaps=())
    record = RunRecord.from_snapshot(
        run_id="05-20261127T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        computed=ComputeResult(signals=signals),
        agents=AgentRunSummary(max_budget_usd=Decimal(5), cost=NO_COST, parts=(part,)),
    )


def _completed(output: RiskAnalystOutput = ANALYST_OUTPUT) -> AgentPartResult:
    return AgentPartResult(RISK_PART, AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED, output)


def _agent_html(inputs: ReportInputs) -> str:
    html = HtmlRunReportRenderer().render_run_report(build_run_report(inputs, (SECTION,)))
    return html[html.index('id="section-raid"') :]


def test_a_code_only_run_shows_no_analyst_block(config: ProgramConfig) -> None:
    data = _data(config, ComputeResult(signals=(RAID_SIGNAL,)))
    assert data["analyst"] is None
    assert data["analyst_note"] is None
    assert "Risk Analyst" not in _html(config, ComputeResult(signals=(RAID_SIGNAL,)))


def test_the_analysts_risks_are_scored_by_code_beside_the_code_signals(
    config: ProgramConfig,
) -> None:
    data = dict(SECTION.build(_agent_inputs(config, _completed())))

    signals = data["signals"]
    assert isinstance(signals, tuple)
    assert [row.signal_id for row in signals] == ["SIG-005-001"]
    analyst = data["analyst"]
    assert isinstance(analyst, AnalystView)
    ranged, critical = analyst.risks
    # L3-4 x I4 (1 day late gives impact 2 from the data; the analyst's 4 is higher). It
    # shares DEP-01 with the code Signal, so it merges into it and its Risk ID is that ID.
    assert (ranged.risk_id, ranged.score, ranged.level) == (
        "SIG-005-001",
        "12\N{EN DASH}16",
        "Elevated to High",
    )
    assert ranged.dm_to_decide
    assert ranged.likelihood.anchors == ("L3 Moderate", "L4 Likely")
    assert ranged.likelihood.settling_evidence == "The provider's confirmed date"
    assert ranged.impact.anchors == ("I4 Major",)
    assert ranged.impact_used == "4"
    assert ranged.impact_note == (
        "Impact 4 is used: the analyst's impact 4 is above the impact 2 computed from the "
        "data (critical-path delay against a Milestone, 1 day)."
    )
    assert ranged.description.basis == "inference"
    assert ranged.evidence.independent_citations == 2
    assert not ranged.escalation
    # The second Risk shares MS-05 too, but the merged Signal already holds a Risk: new ID.
    assert (critical.risk_id, critical.score, critical.level) == ("SIG-005-002", "25", "Critical")
    assert critical.escalation
    assert analyst.escalations == ("SIG-005-002",)
    # Code sets the level: likelihood 4 x impact 3 (none quantifiable) = 12, Elevated.
    assert [row.label for row in analyst.signals] == ["SIG-005-003 (Elevated)"]
    assert not ranged.any_five
    assert analyst.risks[0].description.unverified is None
    rag = data["rag_statuses"]
    assert isinstance(rag, tuple)
    assert [row.label for row in rag] == ["Milestone MS-05: Amber"]
    assert analyst.issues[0].statement.basis == "fact"
    assert analyst.suspected_injections[0].label == "Utterance TR-05-1-U03 (Speaker ID SPK-02)"
    assert analyst.suspected_injections[0].statement.basis is None


def test_the_page_shows_ids_scores_anchors_basis_labels_and_escalation(
    config: ProgramConfig,
) -> None:
    html = _agent_html(_agent_inputs(config, _completed()))

    for needle in (
        "SIG-005-001",
        "Risks proposed by the Risk Analyst, scored by code",
        "<strong>SIG-005-001</strong>: The data load may miss the rehearsal",
        "Risk Score 12\N{EN DASH}16, Elevated to High (DM to decide)",
        "Risk Score 25, Critical",
        "proposed Escalation",
        "<strong>Proposed Escalation:</strong> SIG-005-002 (Critical).",
        "Likelihood 3\N{EN DASH}4 (L3 Moderate, L4 Likely)",
        "Would settle it: The provider&#39;s confirmed date",
        "[inference]",
        "[hypothesis]",
        "[fact]",
        "2 independent Citations (Work Item, Transcript)",
        "Readiness contradicts the Assumption",
        "RAG Status proposals",
        "<strong>Milestone MS-05: Amber</strong>: The load is blocked",
        "Asks the reader to mark everything Green",
    ):
        assert needle in html, needle
    assert "Not yet verified" not in html
    assert "Unverified" not in html


def test_a_statement_left_unverified_by_the_gate_is_marked_with_its_reason(
    config: ProgramConfig,
) -> None:
    claims = {claim.location: claim for claim in analyst_claims(ANALYST_OUTPUT)}
    first = claims["raid_entries[0].description"]
    failed = CheckResult.failed(
        "speaker_ids_match",
        ErrorType.WRONG_SPEAKER,
        "utterance TR-05-1-U03 was said by Speaker ID SPK-01, not Speaker ID SPK-02",
    )
    part = replace(_completed(), unverified_claims=(UnverifiedClaim(first, (failed,)),))

    html = _agent_html(_agent_inputs(config, part))

    reason = "speaker_ids_match: utterance TR-05-1-U03 was said by Speaker ID SPK-01"
    assert f'<span class="unverified">Unverified: {reason}' in html
    assert html.count('class="unverified"') == 1


def _with_proposals(output: RiskAnalystOutput, *rag: dict[str, Any]) -> RiskAnalystOutput:
    reason = {"text": "On track", "basis": "fact", "citations": [WORK_ITEM]}
    proposals = [entry | {"reason": reason} for entry in rag]
    return output.model_copy(
        update={"rag_statuses": tuple(RagStatusProposal.model_validate(p) for p in proposals)}
    )


def test_a_workstream_rag_without_its_finance_data_cannot_be_assessed(
    config: ProgramConfig,
) -> None:
    output = _with_proposals(
        ANALYST_OUTPUT,
        {"subject_type": "Workstream", "subject_id": "WS-A", "status": "Green"},
        {"subject_type": "Milestone", "subject_id": "MS-05", "status": "Amber"},
    )
    inputs = _agent_inputs(config, _completed(output))
    gap = SourceGap(
        operation=SourceOperation.GET_FINANCE,
        datasets=("workstream_budgets", "planned_value", "rate_card"),
        reason=GapReason.DISABLED,
    )
    failures = (
        ComputeFailure(key="finance", status="skipped", reason="no data"),
        ComputeFailure(key="evm", status="skipped", reason="no data"),
    )
    inputs = replace(
        inputs,
        snapshot=replace(inputs.snapshot, gaps=(gap,)),
        computed=replace(inputs.computed, failures=failures),
    )
    rows = dict(SECTION.build(inputs))["rag_statuses"]
    assert isinstance(rows, tuple)
    workstream, milestone, *unproposed = rows
    # Configured Workstreams without a proposal but with the same gap: Cannot assess too.
    assert [row.label for row in unproposed] == [
        f"Workstream {ws.workstream_id}: Cannot assess" for ws in config.workstreams
    ]
    assert workstream.label == "Workstream WS-A: Cannot assess"
    assert workstream.statement.text == (
        "Data missing: workstream_budgets, planned_value, rate_card; not computed: finance, evm."
    )
    assert milestone.label == "Milestone MS-05: Amber"
    assert "Workstream WS-A: Green" not in _agent_html(inputs)


def test_without_the_risk_analyst_every_rag_status_cannot_be_assessed(
    config: ProgramConfig,
) -> None:
    part = AgentPartResult(RISK_PART, AgentRole.RISK_ANALYST, AgentPartStatus.FAILED)
    rows = dict(SECTION.build(_agent_inputs(config, part)))["rag_statuses"]
    assert isinstance(rows, tuple)
    labels = [row.label for row in rows]
    workstreams = [f"Workstream {ws.workstream_id}: Cannot assess" for ws in config.workstreams]
    assert labels == [*workstreams, "Milestone MS-05: Cannot assess"]
    assert rows[0].statement.text == (
        "The Risk Analyst did not complete (Failed: the agent call did not complete)."
    )


def test_a_code_only_run_shows_no_rag_status(config: ProgramConfig) -> None:
    assert _data(config, ComputeResult(signals=(RAID_SIGNAL,)))["rag_statuses"] == ()


def test_the_code_impact_wins_when_the_analyst_is_lower(config: ProgramConfig) -> None:
    late = MILESTONE.model_copy(update={"forecast_date": date(2026, 5, 18)})
    output = RiskAnalystOutput.model_validate(
        {
            "raid_entries": [
                {
                    "raid_type": "Risk",
                    "description": {"text": "Late", "basis": "fact", "citations": [WORK_ITEM]},
                    "anchors": {"milestone_ids": ["MS-05"]},
                    "likelihood": _rated("L", 4),
                    "impact": _rated("I", 2),
                }
            ]
        }
    )
    inputs = _agent_inputs(config, _completed(output))
    milestones = validate_records(Milestone, [late.model_dump(mode="json")], source="m")
    datasets: dict[str, Any] = {"milestones": milestones}
    inputs = replace(inputs, snapshot=replace(inputs.snapshot, datasets=datasets))
    analyst = dict(SECTION.build(inputs))["analyst"]
    assert isinstance(analyst, AnalystView)
    [risk] = analyst.risks

    assert (risk.impact_used, risk.score, risk.level) == ("4", "16", "High")
    assert risk.impact_note == (
        "The impact 4 computed from the data (critical-path delay against a Milestone, "
        "10 days) is used; the analyst's impact 2 is not."
    )


def test_an_empty_analyst_output_says_no_risk(config: ProgramConfig) -> None:
    html = _agent_html(_agent_inputs(config, _completed(RiskAnalystOutput())))
    assert "The Risk Analyst proposed no Risk this week." in html


@pytest.mark.parametrize(
    "status",
    [AgentPartStatus.FAILED, AgentPartStatus.NOT_RUN, AgentPartStatus.STOPPED_AT_CAP],
)
def test_an_incomplete_analyst_step_leaves_the_code_signals_and_one_note(
    config: ProgramConfig, status: AgentPartStatus
) -> None:
    part = AgentPartResult(RISK_PART, AgentRole.RISK_ANALYST, status)
    inputs = _agent_inputs(config, part)
    data = dict(SECTION.build(inputs))

    assert data["analyst"] is None
    expected = f"Risk Analyst: {part.status_text}. Only the Signals found by code are shown."
    assert data["analyst_note"] == expected
    html = _agent_html(inputs)
    assert html.count("Risk Analyst: ") == 1
    assert "SIG-005-001" in html


def test_another_agent_part_leaves_the_section_code_only(config: ProgramConfig) -> None:
    part = AgentPartResult("finance", AgentRole.FINANCE_ANALYST, AgentPartStatus.FAILED)
    data = dict(SECTION.build(_agent_inputs(config, part)))
    assert (data["analyst"], data["analyst_note"]) == (None, None)


def _one_risk(likelihood: dict[str, Any], impact: dict[str, Any]) -> RiskAnalystOutput:
    return RiskAnalystOutput.model_validate(
        {
            "raid_entries": [
                {
                    "raid_type": "Risk",
                    "description": {"text": "Late", "basis": "fact", "citations": [WORK_ITEM]},
                    "anchors": {"milestone_ids": ["MS-05"]},
                    "likelihood": likelihood,
                    "impact": impact,
                }
            ]
        }
    )


def _late_inputs(config: ProgramConfig, output: RiskAnalystOutput, days: int) -> ReportInputs:
    late = MILESTONE.model_copy(update={"forecast_date": date(2026, 5, 8 + days)})
    inputs = _agent_inputs(config, _completed(output))
    milestones = validate_records(Milestone, [late.model_dump(mode="json")], source="m")
    datasets: dict[str, Any] = {"milestones": milestones}
    return replace(inputs, snapshot=replace(inputs.snapshot, datasets=datasets))


def _only_risk(inputs: ReportInputs) -> AnalystRiskRow:
    analyst = dict(SECTION.build(inputs))["analyst"]
    assert isinstance(analyst, AnalystView)
    [risk] = analyst.risks
    return risk


def test_a_raised_range_shows_the_impact_range_that_is_used(config: ProgramConfig) -> None:
    # Analyst 2-5, 10 days late gives 4 from the data: 4-5 is used.
    risk = _only_risk(_late_inputs(config, _one_risk(_rated("L", 4), _rated("I", 2, 5)), 10))

    assert risk.impact_used == "4\N{EN DASH}5"
    assert risk.impact_note == (
        "Impact 4\N{EN DASH}5 is used: the analyst's impact 2\N{EN DASH}5 is above the impact 4 "
        "computed from the data (critical-path delay against a Milestone, 10 days)."
    )


def test_equal_impacts_are_said_to_match(config: ProgramConfig) -> None:
    # 5 days late gives impact 3 from the data; the analyst also says 3.
    risk = _only_risk(_late_inputs(config, _one_risk(_rated("L", 4), _rated("I", 3)), 5))

    assert risk.impact_note == (
        "The analyst's impact 3 matches the impact 3 computed from the data "
        "(critical-path delay against a Milestone, 5 days)."
    )


def test_a_range_whose_top_equals_the_code_impact_says_so(config: ProgramConfig) -> None:
    risk = _only_risk(_late_inputs(config, _one_risk(_rated("L", 4), _rated("I", 2, 3)), 5))

    assert risk.impact_note == (
        "The top of the analyst's impact 2\N{EN DASH}3 matches the impact 3 computed from the "
        "data (critical-path delay against a Milestone, 5 days); impact 3 is used."
    )


def test_an_analyst_risk_lifted_by_the_any_five_rule_says_so(config: ProgramConfig) -> None:
    inputs = _agent_inputs(config, _completed(_one_risk(_rated("L", 5), _rated("I", 1))))
    assert _only_risk(inputs).any_five
    html = _agent_html(inputs)
    # MS-05 is 1 day late: impact 2 from the data. L5 x I2 = 10, Elevated, lifted to High.
    assert "Risk Score 10, High (lifted by the any-5 rule)" in html


def test_a_completed_step_without_its_output_gets_a_fixed_note(config: ProgramConfig) -> None:
    part = AgentPartResult(RISK_PART, AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED)
    data = dict(SECTION.build(_agent_inputs(config, part)))

    assert data["analyst"] is None
    assert data["analyst_note"] == (
        "Risk Analyst: output missing or not a Risk Analyst output. "
        "Only the Signals found by code are shown."
    )


def test_anchor_pairs_name_every_record_type_in_page_order() -> None:
    anchors = SignalAnchors(
        drawdown_ids=("CD-018",),
        utterance_ids=("TR-01-1-U01",),
        assumption_ids=("ASM-01",),
        workstream_ids=("WS-A",),
        milestone_ids=("MS-01",),
        work_item_ids=("A-1",),
        dependency_ids=("DEP-01",),
    )
    assert anchor_pairs(anchors) == (
        ("Dependency", "DEP-01"),
        ("Work Item", "A-1"),
        ("Milestone", "MS-01"),
        ("Workstream", "WS-A"),
        ("Assumption", "ASM-01"),
        ("Utterance", "TR-01-1-U01"),
        ("Drawdown", "CD-018"),
    )


@pytest.mark.parametrize(
    "location", ["raid_entries[0].likelihood.reason", "rag_statuses[0].reason"]
)
def test_an_unverified_rating_or_rag_reason_is_marked(config: ProgramConfig, location: str) -> None:
    claims = {claim.location: claim for claim in analyst_claims(ANALYST_OUTPUT)}
    failed = CheckResult.failed("citations_exist", ErrorType.WRONG_CITATION, "cites INT-999")
    part = replace(_completed(), unverified_claims=(UnverifiedClaim(claims[location], (failed,)),))

    html = _agent_html(_agent_inputs(config, part))

    assert '<span class="unverified">Unverified: citations_exist: cites INT-999</span>' in html
