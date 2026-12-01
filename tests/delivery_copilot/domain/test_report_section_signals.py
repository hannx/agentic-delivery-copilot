"""Run Report section: every Signal of the run by Signal Category, with who raised it."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.signals import Signal, UtteranceCitation, WorkItemCitation
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.history import RunHistory, SignalStatus, TrackedSignal
from delivery_copilot.domain.report_section_signals import (
    EMPTY_TEXT,
    NO_RESPONSE_TEXT,
    SECTION,
    CategoryGroup,
    SignalRow,
)
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.run_signals import RunSignals
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.signal_merge import MergedSignal, SignalMember, SignalSource
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
SAID = UtteranceCitation(utterance_id="TR-05-1-U02", speaker_id="SPK-01")


def _signal(signal_id: str, category: SignalCategory, description: str) -> Signal:
    return Signal(
        signal_id=signal_id,
        category=category,
        anchors=SignalAnchors(work_item_ids=("INT-1",)),
        citations=(WorkItemCitation(work_item_id="INT-1"), SAID),
        week=5,
        level=RiskLevel.HIGH,
        description=description,
    )


RISK = _signal("SIG-004-002", SignalCategory.RISK_AND_STATUS, "DEP-01 is blocked")
SCOPE = _signal("SIG-005-001", SignalCategory.HIDDEN_SCOPE_CREEP, "A quick extra screen")
MERGED = (
    MergedSignal(signal=SCOPE, members=(SignalMember(SignalSource.SCOPE, SCOPE),)),
    MergedSignal(
        signal=RISK,
        members=(SignalMember(SignalSource.CODE, RISK), SignalMember(SignalSource.RISK, RISK)),
    ),
)
RUN_SIGNALS = RunSignals(
    history=RunHistory(
        signals=(
            TrackedSignal(SCOPE, SignalStatus.NEW),
            TrackedSignal(RISK, SignalStatus.ONGOING),
        )
    ),
    merged=MERGED,
    code_signals=(RISK,),
    responding_signal_ids=("SIG-005-001",),
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(config: ProgramConfig, request: str | None = "Focus on cutover") -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=5, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="05-20261201T090507Z",
        snapshot=snapshot,
        request=request,
        created_at=NOW,
        config=config,
    )
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        computed=ComputeResult.empty(),
        run_signals=RUN_SIGNALS,
    )


def test_the_section_is_signals_by_category_at_120() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order, SECTION.datasets) == (
        "signals",
        "Signals by Signal Category",
        120,
        (),
    )


def test_signals_are_grouped_by_category_in_category_order(config: ProgramConfig) -> None:
    data = SECTION.build(_inputs(config))
    citations = ("Work Item INT-1", "Utterance TR-05-1-U02 (Speaker ID SPK-01)")
    assert data["groups"] == (
        CategoryGroup(
            category="4 Hidden scope creep",
            rows=(
                SignalRow(
                    signal_id="SIG-005-001",
                    status="new",
                    level="High",
                    raised_by="Scope Analyst",
                    description="A quick extra screen",
                    citations=citations,
                    responds=True,
                ),
            ),
        ),
        CategoryGroup(
            category="5 Risk and status",
            rows=(
                SignalRow(
                    "SIG-004-002",
                    "ongoing",
                    "High",
                    "Code, Risk Analyst",
                    "DEP-01 is blocked",
                    citations,
                    False,
                ),
            ),
        ),
    )
    assert data["has_request"] is True


def test_the_page_lists_the_signals_responding_to_the_request(config: ProgramConfig) -> None:
    report = build_run_report(_inputs(config), (SECTION,))
    html = HtmlRunReportRenderer().render_run_report(report)
    section = html[html.index('id="section-signals"') :]
    for needle in (
        "Responds to the request: SIG-005-001.",
        "<h3>4 Hidden scope creep</h3>",
        "<th>Responds to the request</th>",
        "<td><strong>SIG-004-002</strong></td>",
        "Code, Risk Analyst",
        "Utterance TR-05-1-U02 (Speaker ID SPK-01)",
    ):
        assert needle in section, needle


def test_a_request_no_signal_answers_says_so(config: ProgramConfig) -> None:
    inputs = replace(_inputs(config), run_signals=replace(RUN_SIGNALS, responding_signal_ids=()))
    data = SECTION.build(inputs)
    assert data["response_text"] == NO_RESPONSE_TEXT


def test_without_a_request_nothing_is_said_about_one(config: ProgramConfig) -> None:
    inputs = _inputs(config, request=None)
    data = SECTION.build(inputs)
    assert data["response_text"] is None
    assert data["has_request"] is False
    html = HtmlRunReportRenderer().render_run_report(build_run_report(inputs, (SECTION,)))
    assert "Responds to the request" not in html


def test_a_run_without_signals_says_so(config: ProgramConfig) -> None:
    inputs = replace(_inputs(config, request=None), run_signals=None)
    data = SECTION.build(inputs)
    assert data["groups"] == ()
    assert data["empty_text"] == EMPTY_TEXT


def test_a_signal_resting_on_an_unverified_statement_is_marked_with_the_reason(
    config: ProgramConfig,
) -> None:
    reason = "speaker_ids_match: utterance TR-05-1-U02 was said by Speaker ID SPK-02"
    signals = replace(RUN_SIGNALS, unverified_signal_ids={"SIG-005-001": reason})
    inputs = replace(_inputs(config), run_signals=signals)

    groups = SECTION.build(inputs)["groups"]
    assert isinstance(groups, tuple)
    assert [row.unverified for group in groups for row in group.rows] == [reason, None]
    html = HtmlRunReportRenderer().render_run_report(build_run_report(inputs, (SECTION,)))
    assert (
        f'<td>A quick extra screen <span class="unverified">Unverified: {reason}</span></td>'
    ) in html
    assert html.count('class="unverified"') == 1
