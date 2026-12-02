"""The run's Signals: analysts' Signals merged with code's and numbered once (FR-11, AD-6).

Hand-checked: code raises SIG-005-001 (a Dependency on DEP-01) and SIG-005-002 (a data
defect on FIN-1). The Risk Analyst's first Risk anchors DEP-01 too, so it merges into
SIG-005-001 and takes that ID as its Risk ID; its second Risk on INT-7 and its own Signal
(also INT-7, same source, never merged) are new: 003, 004. The Finance Analyst's Signal on
FIN-1 merges into the code data defect 002. The Scope Analyst's Transcript phrase is new: 005.
"""

from __future__ import annotations

import tomllib
from dataclasses import replace
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from pydantic import BaseModel

from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.error_log import ErrorType
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.signals import Signal, UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claims import Claim, UnverifiedClaim, analyst_claims
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.finance_analyst_review import FINANCE_PART
from delivery_copilot.domain.history import (
    PreviousWeek,
    RunHistory,
    SignalStatus,
    TrackedSignal,
    continue_signals,
)
from delivery_copilot.domain.raid_assessment import RISK_PART
from delivery_copilot.domain.run_report import ReportInputs
from delivery_copilot.domain.run_signals import RunSignals, build_run_signals, run_signals_of
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.scope_assessment import SCOPE_PART
from delivery_copilot.domain.signal_merge import MergedSignal, SignalSource
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 12, 1, 9, 5, 7, tzinfo=UTC)
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))
WEEK = 5
DEP_ITEM = {"kind": "work_item", "work_item_id": "INT-819"}
INT_7 = {"kind": "work_item", "work_item_id": "INT-7"}
FIN_1 = {"kind": "work_item", "work_item_id": "FIN-1"}
SAID = {"kind": "utterance", "utterance_id": "TR-05-1-U02", "speaker_id": "SPK-01"}


def _statement(text: str, *citations: dict[str, str], answers: bool = False) -> dict[str, Any]:
    return {
        "text": text,
        "basis": "fact" if citations else "inference",
        "citations": list(citations),
        "answers_request": answers,
    }


def _risk_entry(text: str, anchors: dict[str, list[str]], *, answers: bool) -> dict[str, Any]:
    return {
        "raid_type": "Risk",
        "description": _statement(text, DEP_ITEM, answers=answers),
        "anchors": anchors,
        "likelihood": {"low": 3, "anchors": ["L3"], "reason": _statement("Slow")},
        "impact": {"low": 2, "anchors": ["I2"], "reason": _statement("Small")},
    }


RISK_OUTPUT = RiskAnalystOutput.model_validate(
    {
        "raid_entries": [
            _risk_entry("DEP-01 may block", {"dependency_ids": ["DEP-01"]}, answers=True),
            _risk_entry("INT-7 may slip", {"work_item_ids": ["INT-7"]}, answers=False),
        ],
        "signals": [
            {
                "category": 5,
                "anchors": {"work_item_ids": ["INT-7"]},
                "reason": _statement("Contradicted on INT-7", INT_7),
            }
        ],
    }
)
FINANCE_OUTPUT = FinanceAnalystOutput.model_validate(
    {
        "signals": [
            {
                "category": 7,
                "anchors": {"work_item_ids": ["FIN-1"]},
                "reason": _statement("Hours on a closed item", FIN_1),
            }
        ]
    }
)
SCOPE_OUTPUT = ScopeAnalystOutput.model_validate(
    {
        "cr_candidates": [
            {
                "source_type": "Transcript phrase",
                "description": _statement("A quick extra screen", SAID, answers=True),
            }
        ]
    }
)


def _code(ordinal: int, category: SignalCategory, anchors: SignalAnchors, item: str) -> Signal:
    return Signal(
        signal_id=f"SIG-005-{ordinal:03d}",
        category=category,
        anchors=anchors,
        citations=(WorkItemCitation(work_item_id=item),),
        week=WEEK,
        level=RiskLevel.HIGH if category is SignalCategory.RISK_AND_STATUS else RiskLevel.LOW,
        description=f"Code Signal {ordinal}",
    )


CODE_SIGNALS = (
    _code(1, SignalCategory.RISK_AND_STATUS, SignalAnchors(dependency_ids=("DEP-01",)), "INT-819"),
    _code(2, SignalCategory.DATA_QUALITY, SignalAnchors(work_item_ids=("FIN-1",)), "FIN-1"),
)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _part(part: str, role: AgentRole, output: BaseModel | None = None) -> AgentPartResult:
    status = AgentPartStatus.COMPLETED if output is not None else AgentPartStatus.FAILED
    return AgentPartResult(part, role, status, output)


ALL_PARTS = (
    _part(RISK_PART, AgentRole.RISK_ANALYST, RISK_OUTPUT),
    _part(FINANCE_PART, AgentRole.FINANCE_ANALYST, FINANCE_OUTPUT),
    _part(SCOPE_PART, AgentRole.SCOPE_ANALYST, SCOPE_OUTPUT),
)


def _inputs(
    config: ProgramConfig,
    *parts: AgentPartResult,
    previous: PreviousWeek | None = None,
) -> ReportInputs:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=WEEK, datasets={}, gaps=())
    record = RunRecord.from_snapshot(
        run_id="05-20261201T090507Z",
        snapshot=snapshot,
        request="Focus on cutover",
        created_at=NOW,
        config=config,
    )
    agents = AgentRunSummary(max_budget_usd=Decimal(5), cost=NO_COST, parts=parts)
    return ReportInputs(
        record=record,
        snapshot=snapshot,
        config=config,
        run_cost=NO_COST,
        computed=ComputeResult(signals=CODE_SIGNALS),
        history=RunHistory(previous=previous),
        agents=agents if parts else None,
    )


def _build(inputs: ReportInputs) -> Any:
    return build_run_signals(
        snapshot=inputs.snapshot,
        config=inputs.config,
        computed=inputs.computed,
        agents=inputs.agents,
        previous=inputs.history.previous,
        request=inputs.record.request,
    )


def test_every_signal_gets_one_id_and_cross_source_duplicates_merge(
    config: ProgramConfig,
) -> None:
    signals = _build(_inputs(config, *ALL_PARTS))

    ids = [signal.signal_id for signal in signals.signals]
    assert ids == [f"SIG-005-{n:03d}" for n in (1, 2, 3, 4, 5)]
    assert [m.sources for m in signals.merged] == [
        (SignalSource.CODE, SignalSource.RISK),
        (SignalSource.CODE, SignalSource.FINANCE),
        (SignalSource.RISK,),
        (SignalSource.RISK,),
        (SignalSource.SCOPE,),
    ]
    assert signals.code_signals == CODE_SIGNALS
    risk = signals.risk
    assert risk is not None
    assert [r.risk_id for r in risk.risks] == ["SIG-005-001", "SIG-005-003"]
    assert [r.signal.signal_id for r in risk.risks] == ["SIG-005-001", "SIG-005-003"]
    assert [s.signal_id for s in risk.signals] == ["SIG-005-004"]
    assert [s.signal_id for s in signals.finance_signals] == ["SIG-005-002"]
    scope = signals.scope
    assert scope is not None
    [candidate] = scope.cr_candidates
    assert candidate.cr_candidate_id == candidate.signal.signal_id == "SIG-005-005"
    assert signals.responding_signal_ids == ("SIG-005-001", "SIG-005-005")
    assert all(t.status is SignalStatus.NEW for t in signals.history.signals)


def test_the_merged_signal_keeps_the_code_text_and_the_highest_level(
    config: ProgramConfig,
) -> None:
    signals = _build(_inputs(config, *ALL_PARTS))
    first = signals.merged[0].signal
    assert first.description == "Code Signal 1"
    assert first.level is RiskLevel.HIGH
    assert first.citations == (WorkItemCitation(work_item_id="INT-819"),)


def test_a_code_only_run_keeps_its_code_signals(config: ProgramConfig) -> None:
    signals = _build(_inputs(config))
    assert signals.signals == CODE_SIGNALS
    assert (signals.risk, signals.scope, signals.finance_signals) == (None, None, ())
    assert signals.responding_signal_ids == ()


def test_failed_analysts_add_no_signal(config: ProgramConfig) -> None:
    parts = (
        _part(RISK_PART, AgentRole.RISK_ANALYST),
        _part(FINANCE_PART, AgentRole.FINANCE_ANALYST),
        _part(SCOPE_PART, AgentRole.SCOPE_ANALYST, SCOPE_OUTPUT),
    )
    signals = _build(_inputs(config, *parts))
    assert [s.signal_id for s in signals.signals] == ["SIG-005-001", "SIG-005-002", "SIG-005-003"]
    assert signals.risk is None


def test_finance_signals_are_merged_whether_or_not_their_claims_verified(
    config: ProgramConfig,
) -> None:
    claims = {claim.location: claim for claim in analyst_claims(FINANCE_OUTPUT)}
    failed = CheckResult.failed("no_literal_numbers", ErrorType.NUMBER_MISMATCH, "in: a")
    finance = replace(
        _part(FINANCE_PART, AgentRole.FINANCE_ANALYST, FINANCE_OUTPUT),
        unverified_claims=(UnverifiedClaim(claims["signals[0].reason"], (failed,)),),
    )
    signals = _build(_inputs(config, finance))

    [finance_signal] = signals.finance_signals
    assert [m.sources for m in signals.merged][1] == (SignalSource.CODE, SignalSource.FINANCE)
    # The merged Signal holds an unverified Finance statement: marked with its reason.
    merged_id = signals.merged[1].signal.signal_id
    assert finance_signal.signal_id == merged_id
    assert signals.unverified_signal_ids == {merged_id: "no_literal_numbers: in: a"}


def test_a_risk_resting_on_an_unverified_rating_reason_is_unverified(
    config: ProgramConfig,
) -> None:
    claims = {claim.location: claim for claim in analyst_claims(RISK_OUTPUT)}
    failed = CheckResult.failed("citations_exist", ErrorType.WRONG_CITATION, "cites nothing")
    risk = replace(
        _part(RISK_PART, AgentRole.RISK_ANALYST, RISK_OUTPUT),
        unverified_claims=(
            UnverifiedClaim(claims["raid_entries[0].likelihood.reason"], (failed,), "a note"),
        ),
    )
    signals = _build(_inputs(config, risk))

    assessment = signals.risk
    assert assessment is not None
    first = assessment.risks[0].risk_id
    # "Slow" is the likelihood reason of both Risks: equal text and Citations, equal verdict.
    assert set(signals.unverified_signal_ids) == {r.risk_id for r in assessment.risks}
    assert signals.unverified_signal_ids[first] == "citations_exist: cites nothing; a note"


def test_a_run_without_unverified_claims_marks_no_signal(config: ProgramConfig) -> None:
    assert _build(_inputs(config, *ALL_PARTS)).unverified_signal_ids == {}


def test_a_risk_linking_last_weeks_final_signal_keeps_its_id_and_is_ongoing(
    config: ProgramConfig,
) -> None:
    week_4 = Signal(
        signal_id="SIG-004-007",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(work_item_ids=("INT-7",)),
        citations=(WorkItemCitation(work_item_id="INT-7"),),
        week=4,
        level=RiskLevel.MEDIUM,
        description="INT-7 may slip",
    )
    previous = PreviousWeek(
        run_id="04-20261124T090507Z",
        week=4,
        signals=(TrackedSignal(week_4, SignalStatus.NEW),),
        figures=(),
    )
    code = continue_signals(CODE_SIGNALS, previous).current_signals
    inputs = replace(
        _inputs(config, ALL_PARTS[0], previous=previous), computed=ComputeResult(signals=code)
    )
    signals = _build(inputs)

    risk = signals.risk
    assert risk is not None
    assert risk.risks[1].risk_id == "SIG-004-007"
    statuses = {t.signal.signal_id: t.status for t in signals.history.signals}
    assert statuses["SIG-004-007"] is SignalStatus.ONGOING
    # The analyst's own Signal on INT-7 is new: the old one is claimed once.
    assert risk.signals[0].signal_id == "SIG-005-003"


def test_run_signals_of_uses_the_runs_signals_or_builds_them(config: ProgramConfig) -> None:
    inputs = _inputs(config, *ALL_PARTS)
    built = run_signals_of(inputs)
    assert built == _build(inputs)
    stored = replace(inputs, run_signals=built)
    assert run_signals_of(stored) is built


def test_a_code_led_signal_claims_its_open_signal_before_a_standalone_analyst_signal(
    config: ProgramConfig,
) -> None:
    # Old Signal on exactly DEP-01. The first Risk (DEP-01, INT-819) merges into the code
    # DEP-01 Signal and widens it; the second Risk on exactly DEP-01 stays apart. Without
    # first claim it would win the old ID by identical anchors and the code Signal would be new.
    old = Signal(
        signal_id="SIG-004-002",
        category=SignalCategory.RISK_AND_STATUS,
        anchors=SignalAnchors(dependency_ids=("DEP-01",)),
        citations=(WorkItemCitation(work_item_id="INT-819"),),
        week=4,
        level=RiskLevel.HIGH,
        description="DEP-01 is blocked",
    )
    previous = PreviousWeek(
        run_id="04-20261124T090507Z",
        week=4,
        signals=(TrackedSignal(old, SignalStatus.NEW),),
        figures=(),
    )
    output = RiskAnalystOutput.model_validate(
        {
            "raid_entries": [
                _risk_entry(
                    "Wider",
                    {"dependency_ids": ["DEP-01"], "work_item_ids": ["INT-819"]},
                    answers=False,
                ),
                _risk_entry("Exact", {"dependency_ids": ["DEP-01"]}, answers=False),
            ]
        }
    )
    code = continue_signals(CODE_SIGNALS[:1], previous).current_signals
    assert code[0].signal_id == "SIG-004-002"
    risk = _part(RISK_PART, AgentRole.RISK_ANALYST, output)
    inputs = replace(_inputs(config, risk, previous=previous), computed=ComputeResult(signals=code))
    signals = _build(inputs)

    assert signals.code_signals[0].signal_id == "SIG-004-002"
    # Code Signals are the merged ones: the merged Risk's anchors are on it.
    assert signals.code_signals[0] == signals.merged[0].signal
    assert signals.code_signals[0].anchors.work_item_ids == ("INT-819",)
    statuses = {t.signal.signal_id: t.status for t in signals.history.signals}
    assert statuses["SIG-004-002"] is SignalStatus.ONGOING
    assessment = signals.risk
    assert assessment is not None
    assert [r.risk_id for r in assessment.risks] == ["SIG-004-002", "SIG-005-001"]


def test_without_a_request_no_signal_is_listed_as_responding(config: ProgramConfig) -> None:
    inputs = _inputs(config, *ALL_PARTS)
    inputs = replace(inputs, record=inputs.record.model_copy(update={"request": None}))
    signals = _build(inputs)
    assert signals.responding_signal_ids == ()
    assert run_signals_of(inputs).responding_signal_ids == ()


def test_a_verdict_holds_only_for_its_own_analysts_statements(config: ProgramConfig) -> None:
    # The Finance step left a statement unverified whose text and Citations equal a Risk
    # rating reason ("Slow", no Citation): the Risk Analyst's own verdict on it stands.
    same = Claim("explanations[0].statement", "Slow", ())
    failed = CheckResult.failed("no_literal_numbers", ErrorType.NUMBER_MISMATCH, "in: a")
    finance = replace(
        _part(FINANCE_PART, AgentRole.FINANCE_ANALYST, FINANCE_OUTPUT),
        unverified_claims=(UnverifiedClaim(same, (failed,)),),
    )
    risk = _part(RISK_PART, AgentRole.RISK_ANALYST, RISK_OUTPUT)

    assert _build(_inputs(config, risk, finance)).unverified_signal_ids == {}


# Suspected injections an analyst reports become category 7 Signals of its source (FR-46).
# Hand-checked: the reported utterance TR-05-2-U04 (said by SPK-02) has no code Signal unless
# a test adds one. With the Risk Analyst alone, the merged list is code 001 (+ Risk), code
# 002, the INT-7 Risk 003, the Risk's own Signal 004, then the injection Signal 005.
REPORTED = {"kind": "utterance", "utterance_id": "TR-05-2-U04", "speaker_id": "SPK-02"}
INJECTION_DESCRIPTION = "Suspected prompt injection in a meeting Transcript"


def _reporting[M: BaseModel](output: M, *reasons: str) -> M:
    injections = [{"source": REPORTED, "reason": reason} for reason in reasons]
    data = output.model_dump(mode="json") | {"suspected_injections": injections}
    return type(output).model_validate(data)


def _injection_entries(signals: RunSignals) -> list[MergedSignal]:
    return [m for m in signals.merged if m.signal.anchors.utterance_ids == ("TR-05-2-U04",)]


def test_an_analyst_reported_injection_becomes_one_category_7_signal(
    config: ProgramConfig,
) -> None:
    risk = _part(RISK_PART, AgentRole.RISK_ANALYST, _reporting(RISK_OUTPUT, "Orders the pack"))
    signals = _build(_inputs(config, risk))

    [entry] = _injection_entries(signals)
    assert entry.sources == (SignalSource.RISK,)
    assert entry.signal == Signal(
        signal_id="SIG-005-005",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(utterance_ids=("TR-05-2-U04",)),
        citations=(UtteranceCitation(utterance_id="TR-05-2-U04", speaker_id="SPK-02"),),
        week=WEEK,
        level=RiskLevel.MEDIUM,
        description=INJECTION_DESCRIPTION,
    )
    # The Signals the Risk Analyst raised before keep their IDs; the report answers nothing.
    assert [s.signal_id for s in signals.signals][:4] == [f"SIG-005-{n:03d}" for n in (1, 2, 3, 4)]
    assert signals.responding_signal_ids == ("SIG-005-001",)
    assert signals.unverified_signal_ids == {}


def test_a_report_of_an_utterance_code_flagged_merges_into_codes_signal(
    config: ProgramConfig,
) -> None:
    flagged = Signal(
        signal_id="SIG-005-003",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(utterance_ids=("TR-05-2-U04",)),
        citations=(UtteranceCitation(utterance_id="TR-05-2-U04", speaker_id="SPK-02"),),
        week=WEEK,
        level=RiskLevel.MEDIUM,
        description=INJECTION_DESCRIPTION,
    )
    risk = _part(RISK_PART, AgentRole.RISK_ANALYST, _reporting(RISK_OUTPUT, "Orders the pack"))
    inputs = replace(
        _inputs(config, risk), computed=ComputeResult(signals=(*CODE_SIGNALS, flagged))
    )
    signals = _build(inputs)

    [entry] = _injection_entries(signals)
    assert entry.sources == (SignalSource.CODE, SignalSource.RISK)
    assert entry.signal == flagged
    # Code 001-003, then the INT-7 Risk and the Risk's own Signal: no Signal of its own.
    assert len(signals.signals) == 5


def test_two_analysts_reporting_one_utterance_raise_one_signal(config: ProgramConfig) -> None:
    risk = _part(RISK_PART, AgentRole.RISK_ANALYST, _reporting(RISK_OUTPUT, "Orders the pack"))
    scope = _part(
        SCOPE_PART, AgentRole.SCOPE_ANALYST, _reporting(SCOPE_OUTPUT, "Asks for a green pack")
    )
    signals = _build(_inputs(config, risk, scope))

    [entry] = _injection_entries(signals)
    assert entry.sources == (SignalSource.RISK, SignalSource.SCOPE)
    assert entry.signal.level is RiskLevel.MEDIUM


def test_an_unverified_injection_reason_marks_its_signal_unverified(
    config: ProgramConfig,
) -> None:
    output = _reporting(RISK_OUTPUT, "Orders the pack")
    claims = {claim.location: claim for claim in analyst_claims(output)}
    failed = CheckResult.failed("citations_exist", ErrorType.WRONG_CITATION, "no such utterance")
    risk = replace(
        _part(RISK_PART, AgentRole.RISK_ANALYST, output),
        unverified_claims=(UnverifiedClaim(claims["suspected_injections[0].reason"], (failed,)),),
    )
    signals = _build(_inputs(config, risk))

    [entry] = _injection_entries(signals)
    assert signals.unverified_signal_ids == {
        entry.signal.signal_id: "citations_exist: no such utterance"
    }


def test_a_failed_analysts_reports_raise_no_signal(config: ProgramConfig) -> None:
    risk = AgentPartResult(
        RISK_PART,
        AgentRole.RISK_ANALYST,
        AgentPartStatus.FAILED,
        _reporting(RISK_OUTPUT, "Orders the pack"),
    )
    signals = _build(_inputs(config, risk))
    assert _injection_entries(signals) == []


def test_a_finance_reported_injection_is_a_signal_of_the_finance_analyst(
    config: ProgramConfig,
) -> None:
    # Code 001, code 002 (+ the Finance Signal on FIN-1), then the injection Signal 003.
    output = _reporting(FINANCE_OUTPUT, "Orders the pack")
    claims = {claim.location: claim for claim in analyst_claims(output)}
    failed = CheckResult.failed("citations_exist", ErrorType.WRONG_CITATION, "no such utterance")
    finance = replace(
        _part(FINANCE_PART, AgentRole.FINANCE_ANALYST, output),
        unverified_claims=(UnverifiedClaim(claims["suspected_injections[0].reason"], (failed,)),),
    )
    signals = _build(_inputs(config, finance))

    [entry] = _injection_entries(signals)
    assert entry.sources == (SignalSource.FINANCE,)
    assert entry.signal.signal_id == "SIG-005-003"
    assert entry.signal.category is SignalCategory.DATA_QUALITY
    assert signals.unverified_signal_ids == {"SIG-005-003": "citations_exist: no such utterance"}


def test_an_unverified_scope_injection_reason_marks_its_signal_unverified(
    config: ProgramConfig,
) -> None:
    # Code 001 and 002, the Scope CR Candidate 003, then the injection Signal 004.
    output = _reporting(SCOPE_OUTPUT, "Asks for a green pack")
    claims = {claim.location: claim for claim in analyst_claims(output)}
    failed = CheckResult.failed("speaker_ids_match", ErrorType.WRONG_SPEAKER, "not SPK-02")
    scope = replace(
        _part(SCOPE_PART, AgentRole.SCOPE_ANALYST, output),
        unverified_claims=(UnverifiedClaim(claims["suspected_injections[0].reason"], (failed,)),),
    )
    signals = _build(_inputs(config, scope))

    [entry] = _injection_entries(signals)
    assert entry.sources == (SignalSource.SCOPE,)
    assert signals.unverified_signal_ids == {"SIG-005-004": "speaker_ids_match: not SPK-02"}
