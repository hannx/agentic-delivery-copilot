"""Run Report section Verification gate: Claims checked, revisions and unverified Claims."""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.error_log import ErrorType
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.support_verifier import SupportAgreement, SupportFinding
from delivery_copilot.adapters.run_report_html import HtmlRunReportRenderer
from delivery_copilot.domain.agent_run import (
    AgentPartResult,
    AgentPartStatus,
    AgentRunSummary,
    SupportStatus,
)
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_support import JudgedClaim, SupportPair, support_result
from delivery_copilot.domain.claims import UnverifiedClaim, analyst_claims
from delivery_copilot.domain.report_section_verification_gate import (
    CODE_TEXT,
    NO_ANALYST_TEXT,
    PACK_TEXT,
    SECTION,
    AnalystGateRow,
    SupportCounts,
    UnverifiedRow,
)
from delivery_copilot.domain.run_report import ReportInputs, build_run_report
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
SAID = {"kind": "utterance", "utterance_id": "TR-07-3-U06", "speaker_id": "P-002"}
OUTPUT = RiskAnalystOutput.model_validate(
    {
        "signals": [
            {
                "category": 5,
                "anchors": {"utterance_ids": ["TR-07-3-U06"]},
                "reason": {"text": "The gateway may be late", "basis": "fact", "citations": [SAID]},
            }
        ],
        "suspected_injections": [{"source": SAID, "reason": "It asks to hide risks"}],
    }
)
WRONG = CheckResult.failed(
    "speaker_ids_match",
    ErrorType.WRONG_SPEAKER,
    "utterance TR-07-3-U06 was said by Speaker ID P-018, not Speaker ID P-002",
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _inputs(config: ProgramConfig, *parts: AgentPartResult) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=7, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="07-20261201T090507Z", snapshot=snapshot, request=None, created_at=NOW, config=config
    )
    agents = AgentRunSummary(max_budget_usd=Decimal(5), cost=NO_COST, parts=parts)
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        agents=agents if parts else None,
    )


def _risk() -> AgentPartResult:
    [claim, _] = analyst_claims(OUTPUT)
    return AgentPartResult(
        "risk",
        AgentRole.RISK_ANALYST,
        AgentPartStatus.COMPLETED,
        OUTPUT,
        unverified_claims=(UnverifiedClaim(claim, (WRONG,), "still failing after 2 revisions"),),
        revisions=2,
    )


def _html(inputs: ReportInputs) -> str:
    html = HtmlRunReportRenderer().render_run_report(build_run_report(inputs, (SECTION,)))
    return html[html.index('id="section-verification_gate"') :]


def test_the_section_is_the_verification_gate_at_125() -> None:
    assert (SECTION.key, SECTION.title, SECTION.order, SECTION.datasets) == (
        "verification_gate",
        "Verification gate",
        125,
        (),
    )


def test_each_analyst_shows_claims_checked_revisions_and_unverified_claims(
    config: ProgramConfig,
) -> None:
    scope = AgentPartResult(
        "scope", AgentRole.SCOPE_ANALYST, AgentPartStatus.COMPLETED, ScopeAnalystOutput()
    )
    finance = AgentPartResult("finance", AgentRole.FINANCE_ANALYST, AgentPartStatus.TIMED_OUT)

    data = SECTION.build(_inputs(config, _risk(), finance, scope))

    reason = f"speaker_ids_match: {WRONG.detail}; still failing after 2 revisions"
    assert data["rows"] == (
        AnalystGateRow(
            label="Risk Analyst (risk)",
            claims_checked=2,
            revisions=2,
            unverified=(UnverifiedRow("signals[0].reason", "The gateway may be late", reason),),
        ),
        AnalystGateRow(
            label="Finance Analyst (finance)",
            claims_checked=None,
            revisions=0,
            unverified=(),
            note="Not checked: Stopped: the call timed out.",
        ),
        AnalystGateRow(label="Scope Analyst (scope)", claims_checked=0, revisions=0, unverified=()),
    )


def test_the_page_lists_every_unverified_claim_with_its_reason(config: ProgramConfig) -> None:
    html = _html(_inputs(config, _risk()))

    for needle in (
        CODE_TEXT,
        PACK_TEXT,
        "<h3>Risk Analyst (risk)</h3>",
        "Claims checked: 2. Revisions made: 2. Unverified Claims: 1.",
        "<code>signals[0].reason</code>: The gateway may be late",
        "Unverified: speaker_ids_match: utterance TR-07-3-U06 was said by Speaker ID P-018",
    ):
        assert needle in html, needle
    assert "No model checked whether the cited text supports each Claim." in html


def _judged(location: str, finding: SupportFinding, text: str = "Own words") -> JudgedClaim:
    return JudgedClaim(location, SupportPair(text, "Cited"), finding)


def _with_support(
    config: ProgramConfig, agreement: SupportAgreement | None
) -> tuple[AnalystGateRow, str]:
    """A risk analyst with four judged Claims: one fixed, one still rejected; one not judged."""
    [claim, reason] = analyst_claims(OUTPUT)
    rejected = support_result(SupportFinding.OTHER_SUBJECT, claim)
    part = replace(
        _risk(),
        unverified_claims=(
            UnverifiedClaim(claim, (rejected,), "still failing after 2 revisions"),
            UnverifiedClaim(reason, (), "not checked by the model: the call crashed"),
        ),
        judged_claims=(
            _judged("a", SupportFinding.SUPPORTED),
            _judged("b", SupportFinding.SAYS_LESS),
            _judged("b", SupportFinding.SUPPORTED, "Other words"),
            _judged(claim.location, SupportFinding.OTHER_SUBJECT),
            _judged(claim.location, SupportFinding.OTHER_SUBJECT, "Other words"),
        ),
    )
    inputs = _inputs(config, part)
    assert inputs.agents is not None
    agents = replace(inputs.agents, support=SupportStatus(agreement))
    inputs = replace(inputs, agents=agents)
    rows = SECTION.build(inputs)["rows"]
    assert isinstance(rows, tuple)
    return rows[0], _html(inputs)


def test_each_analyst_shows_what_the_model_judged_rejected_and_did_not_check(
    config: ProgramConfig,
) -> None:
    row, html = _with_support(config, None)

    assert row.support == SupportCounts(
        judged=3, not_supported=2, still_not_supported=1, not_checked=1
    )
    assert (
        "Claims judged by the model: 3. Found not supported: 2 (still not supported at the end: 1)."
        " Not checked: 1." in html
    )
    assert "Its verdicts are provisional" in html
    assert PACK_TEXT in html
    assert "SteerCo Pack" in PACK_TEXT


def test_a_measured_agreement_replaces_provisional(config: ProgramConfig) -> None:
    agreement = SupportAgreement(
        verifier_version="v", compared=24, agreed=20, unsupported=6, caught=4
    )

    _, html = _with_support(config, agreement)

    assert "agreed with the author on 20 of 24 labelled Claims" in html
    assert "caught 4 of the 6 the author found not supported" in html
    assert "some examples were chosen because this verifier had rejected them" in html
    assert "provisional" not in html


def test_an_agreement_without_unsupported_claims_says_what_it_does_not_show(
    config: ProgramConfig,
) -> None:
    agreement = SupportAgreement(
        verifier_version="v", compared=24, agreed=24, unsupported=0, caught=0
    )

    _, html = _with_support(config, agreement)

    assert "does not show whether it would catch one" in html
    assert "caught" not in html


def test_a_claim_nobody_checked_does_not_read_as_failed(config: ProgramConfig) -> None:
    _, html = _with_support(config, None)
    assert "Unverified: not checked by the model: the call crashed" in html


def test_an_analyst_whose_claims_all_passed_says_so(config: ProgramConfig) -> None:
    part = AgentPartResult("risk", AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED, OUTPUT)
    assert "Every Claim passed." in _html(_inputs(config, part))


def test_a_code_only_run_says_no_claim_was_checked(config: ProgramConfig) -> None:
    assert NO_ANALYST_TEXT in _html(_inputs(config))
