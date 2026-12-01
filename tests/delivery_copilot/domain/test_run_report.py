"""The Run Report view: header, data-gap notices, sections and run cost (FR-17, NFR-4, NFR-5)."""

from __future__ import annotations

import tomllib
from collections.abc import Mapping
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest

from delivery_contracts.base import ContractModel
from delivery_contracts.boundary import ValidationResult, validate_records
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program import Program, Workstream
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.source import WEEK_OPERATIONS, SourceOperation
from delivery_copilot.domain.agent_run import (
    AgentPartResult,
    AgentPartStatus,
    AgentRunSummary,
    format_budget_line,
)
from delivery_copilot.domain.errors import CopilotError, RunReportSectionError
from delivery_copilot.domain.run_report import (
    AUDIENCE_LABEL,
    INCOMPLETE_TEXT,
    NO_GAPS_TEXT,
    NO_SECTION_TEXT,
    OPERATION_LABELS,
    SYNTHETIC_LABEL,
    AgentNotice,
    DataGapNotice,
    ReportInputs,
    SectionData,
    SectionSpec,
    build_run_report,
    data_gap_notices,
    format_run_cost,
)
from delivery_copilot.domain.runs import GapReason, RunRecord, SourceGap, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)
RUN_ID = "03-20261127T090507Z"
PROGRAM = {
    "program_id": "PRG-ERP",
    "name": "Test Program",
    "start_date": date(2026, 3, 2),
    "weeks": 10,
}
WORKSTREAM = {"workstream_id": "WS-FIN", "program_id": "PRG-ERP", "name": "Finance"}
NO_COST = RunCost(calls=0, calls_without_cost=0, usage=Usage(), cost_usd=Decimal(0))


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def _no_data(inputs: ReportInputs) -> SectionData:
    return {}


def _section(key: str, order: int, datasets: tuple[str, ...] = ()) -> SectionSpec:
    return SectionSpec(
        key=key, title=key.replace("_", " ").title(), order=order, datasets=datasets, build=_no_data
    )


def _snapshot(
    gaps: tuple[SourceGap, ...] = (), workstreams: tuple[object, ...] = (WORKSTREAM,)
) -> WeekSnapshot:
    datasets: Mapping[str, ValidationResult[ContractModel]] = {
        "program": validate_records(Program, [PROGRAM], source="program"),
        "workstreams": validate_records(Workstream, list(workstreams), source="workstreams"),
    }
    return WeekSnapshot(program_id="PRG-ERP", week=3, datasets=datasets, gaps=gaps)


def _inputs(
    config: ProgramConfig,
    snapshot: WeekSnapshot,
    request: str | None = "Weekly cut",
    run_cost: RunCost = NO_COST,
) -> ReportInputs:
    record = RunRecord.from_snapshot(
        run_id=RUN_ID, snapshot=snapshot, request=request, created_at=NOW, config=config
    )
    return ReportInputs(record=record, snapshot=snapshot, config=config, run_cost=run_cost)


def _gap(operation: SourceOperation, datasets: tuple[str, ...], reason: GapReason) -> SourceGap:
    return SourceGap(operation=operation, datasets=datasets, reason=reason)


# --- header ---


def test_header_holds_program_week_run_request_and_labels(config: ProgramConfig) -> None:
    report = build_run_report(_inputs(config, _snapshot()), ())
    assert report.program_id == "PRG-ERP"
    assert report.program_name == "Test Program"
    assert report.week == 3
    assert report.run_id == RUN_ID
    assert report.created_at == "2026-11-27 09:05:07 UTC"
    assert report.request == "Weekly cut"
    assert report.synthetic_label == SYNTHETIC_LABEL == "Synthetic data, fictional company"
    assert report.audience_label == AUDIENCE_LABEL == "For the DM only"


def test_created_at_is_shown_in_utc_whatever_the_record_holds(config: ProgramConfig) -> None:
    inputs = _inputs(config, _snapshot())
    plus_two = inputs.record.created_at.astimezone(timezone(timedelta(hours=2)))
    record = inputs.record.model_copy(update={"created_at": plus_two})
    moved = ReportInputs(
        record=record, snapshot=inputs.snapshot, config=config, run_cost=inputs.run_cost
    )
    assert build_run_report(moved, ()).created_at == "2026-11-27 09:05:07 UTC"


def test_program_name_is_none_when_the_program_record_did_not_load(
    config: ProgramConfig,
) -> None:
    snapshot = WeekSnapshot(program_id="PRG-ERP", week=3, datasets={}, gaps=())
    assert build_run_report(_inputs(config, snapshot, request=None), ()).program_name is None


# --- data-gap notices ---


def test_no_gaps_and_no_quarantine_says_every_source_loaded(config: ProgramConfig) -> None:
    report = build_run_report(_inputs(config, _snapshot()), ())
    assert report.notices == ()
    assert report.no_gaps_text == NO_GAPS_TEXT == "No data gaps: every source loaded in full."


def test_every_week_operation_has_a_label() -> None:
    assert set(OPERATION_LABELS) == set(WEEK_OPERATIONS)
    assert OPERATION_LABELS[SourceOperation.GET_TRANSCRIPTS] == "Transcripts"
    assert OPERATION_LABELS[SourceOperation.GET_FINANCE] == "Finance"
    assert OPERATION_LABELS[SourceOperation.GET_WORK_ITEMS] == "Work Items"


def test_a_missing_operation_names_its_datasets_reason_and_affected_sections() -> None:
    gap = _gap(SourceOperation.GET_FINANCE, ("contract", "rate_card"), GapReason.TIMEOUT)
    sections = (
        _section("finance", 200, ("contract",)),
        _section("raid", 500, ("assumptions",)),
        _section("burn", 210, ("rate_card", "work_items")),
    )
    assert data_gap_notices(_snapshot(gaps=(gap,)), sections) == (
        DataGapNotice(
            label="Finance",
            operation="get_finance",
            status="missing",
            reasons=("the source did not answer in time",),
            datasets=("contract", "rate_card"),
            quarantined_count=0,
            affected_sections=("Finance", "Burn"),
        ),
    )


def test_quarantined_records_make_a_partial_notice_with_their_count() -> None:
    bad = ({"name": 3}, {"workstream_id": ""}, WORKSTREAM)
    sections = (_section("people", 100, ("workstreams", "people")),)
    assert data_gap_notices(_snapshot(workstreams=bad), sections) == (
        DataGapNotice(
            label="Program",
            operation="get_program",
            status="partial",
            reasons=(),
            datasets=("workstreams",),
            quarantined_count=2,
            affected_sections=("People",),
        ),
    )


def test_gaps_and_quarantine_of_one_operation_make_one_missing_notice() -> None:
    gap = _gap(SourceOperation.GET_PROGRAM, ("people",), GapReason.MISSING_DATASET)
    notices = data_gap_notices(_snapshot(gaps=(gap,), workstreams=({"name": 3},)), ())
    assert notices == (
        DataGapNotice(
            label="Program",
            operation="get_program",
            status="missing",
            reasons=("the reply did not hold this dataset",),
            datasets=("workstreams", "people"),
            quarantined_count=1,
            affected_sections=(),
        ),
    )


def test_notices_follow_interface_order_and_reasons_are_not_repeated() -> None:
    gaps = (
        _gap(SourceOperation.GET_TRANSCRIPTS, ("transcripts",), GapReason.DISABLED),
        _gap(SourceOperation.GET_CONTEXT, ("milestones",), GapReason.NOT_A_LIST),
        _gap(SourceOperation.GET_CONTEXT, ("skus",), GapReason.NOT_A_LIST),
    )
    notices = data_gap_notices(_snapshot(gaps=gaps), ())
    assert [notice.label for notice in notices] == ["Context", "Transcripts"]
    assert notices[0].reasons == ("the dataset was not a list of records",)
    assert notices[0].datasets == ("milestones", "skus")
    assert notices[1].reasons == ("the source is turned off for this run",)


def test_report_carries_the_no_section_text_for_notices_without_sections(
    config: ProgramConfig,
) -> None:
    gap = _gap(SourceOperation.GET_TRANSCRIPTS, ("transcripts",), GapReason.DISABLED)
    report = build_run_report(_inputs(config, _snapshot(gaps=(gap,))), ())
    assert report.notices[0].affected_sections == ()
    assert report.no_section_text == NO_SECTION_TEXT == "No report section uses this data yet"
    assert report.no_gaps_text == NO_GAPS_TEXT


# --- sections ---


def test_sections_are_ordered_and_built_from_the_inputs(config: ProgramConfig) -> None:
    def build(inputs: ReportInputs) -> SectionData:
        return {"week": inputs.record.week}

    spec = SectionSpec(key="weekly", title="Weekly", order=10, datasets=(), build=build)
    report = build_run_report(
        _inputs(config, _snapshot()), (_section("late", 900), spec, _section("early", 100))
    )
    assert [section.key for section in report.sections] == ["weekly", "early", "late"]
    assert report.sections[0].data == {"week": 3}
    assert report.sections[0].title == "Weekly"
    assert not report.sections[0].incomplete


def test_equal_order_numbers_are_ordered_by_key(config: ProgramConfig) -> None:
    report = build_run_report(_inputs(config, _snapshot()), (_section("b", 1), _section("a", 1)))
    assert [section.key for section in report.sections] == ["a", "b"]


def test_a_section_touched_by_a_gap_or_quarantine_is_incomplete(config: ProgramConfig) -> None:
    gap = _gap(SourceOperation.GET_FINANCE, ("contract",), GapReason.ERROR_REPLY)
    snapshot = _snapshot(gaps=(gap,), workstreams=({"name": 3},))
    sections = (
        _section("finance", 200, ("contract", "rate_card")),
        _section("people", 300, ("workstreams",)),
        _section("raid", 500, ("assumptions",)),
    )
    report = build_run_report(_inputs(config, snapshot), sections)
    assert {section.key: section.incomplete for section in report.sections} == {
        "finance": True,
        "people": True,
        "raid": False,
    }
    assert report.incomplete_text == INCOMPLETE_TEXT == "Incomplete: see data-gap notice"


def test_duplicate_section_keys_are_refused(config: ProgramConfig) -> None:
    with pytest.raises(RunReportSectionError, match="finance"):
        build_run_report(
            _inputs(config, _snapshot()), (_section("finance", 1), _section("finance", 2))
        )


@pytest.mark.parametrize("key", ["", "Finance", "1st", "fin-ance", "../x", "fin ance"])
def test_section_key_must_be_a_lowercase_code_name(key: str) -> None:
    with pytest.raises(RunReportSectionError, match="key"):
        _section(key, 1)


def test_section_datasets_must_be_source_datasets() -> None:
    with pytest.raises(RunReportSectionError, match="nonsense"):
        _section("finance", 1, ("contract", "nonsense"))


def test_section_title_must_not_be_blank() -> None:
    with pytest.raises(RunReportSectionError, match="title"):
        SectionSpec(key="finance", title=" ", order=1, datasets=(), build=_no_data)


def test_section_errors_are_copilot_errors() -> None:
    assert issubclass(RunReportSectionError, CopilotError)


# --- run cost ---


def test_a_code_only_run_costs_nothing() -> None:
    assert format_run_cost(NO_COST) == "No agent calls (code-only run): USD 0.0000"


def test_a_fully_costed_run_shows_cost_to_four_places_calls_and_tokens() -> None:
    cost = RunCost(
        calls=3,
        calls_without_cost=0,
        usage=Usage(input_tokens=1000, output_tokens=200, cache_read_input_tokens=34),
        cost_usd=Decimal("0.123456"),
    )
    assert format_run_cost(cost) == "USD 0.1235, 3 agent calls, 1234 tokens"


def test_rounding_is_half_up_at_presentation() -> None:
    cost = RunCost(calls=1, calls_without_cost=0, usage=Usage(), cost_usd=Decimal("0.00005"))
    assert format_run_cost(cost) == "USD 0.0001, 1 agent call, 0 tokens"


def test_a_call_without_cost_makes_the_run_not_traced() -> None:
    cost = RunCost(calls=4, calls_without_cost=1, usage=Usage(), cost_usd=Decimal("0.5"))
    assert format_run_cost(cost) == "Not traced: 1 of 4 agent calls reported no cost"


def test_report_carries_the_formatted_run_cost(config: ProgramConfig) -> None:
    report = build_run_report(_inputs(config, _snapshot()), ())
    assert report.run_cost == "No agent calls (code-only run): USD 0.0000"


# --- agent work and spend cap (Story 3.2) ---


def _summary() -> AgentRunSummary:
    return AgentRunSummary(
        max_budget_usd=Decimal(1),
        cost=RunCost(
            calls=2, calls_without_cost=0, usage=Usage(input_tokens=10), cost_usd=Decimal("1.2")
        ),
        parts=(
            AgentPartResult("risk", AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED),
            AgentPartResult("finance", AgentRole.FINANCE_ANALYST, AgentPartStatus.FAILED),
            AgentPartResult("scope", AgentRole.SCOPE_ANALYST, AgentPartStatus.NOT_RUN),
        ),
    )


def test_a_run_without_agents_has_no_budget_line_or_agent_notices(config: ProgramConfig) -> None:
    report = build_run_report(_inputs(config, _snapshot()), ())
    assert report.budget_line is None
    assert report.agent_notices == ()
    assert report.agent_notices_title == "Data-gap notice: missing analysis"


def test_incomplete_agent_parts_become_notices_and_the_budget_line_is_shown(
    config: ProgramConfig,
) -> None:
    inputs = replace(_inputs(config, _snapshot()), agents=_summary())
    report = build_run_report(inputs, ())
    assert report.agent_notices == (
        AgentNotice(
            part="finance",
            role="finance_analyst",
            status="Failed: the agent call did not complete",
            label="Finance analysis",
        ),
        AgentNotice(
            part="scope",
            role="scope_analyst",
            status="Not run: the run's spend cap was reached",
            label="Scope analysis",
        ),
    )
    assert report.budget_line == format_budget_line(_summary())


def test_a_failed_parts_reason_is_on_its_notice(config: ProgramConfig) -> None:
    reason = "subtype success; API status 401; CLI said: Invalid API key [SECRET]"
    failed = AgentPartResult(
        "finance", AgentRole.FINANCE_ANALYST, AgentPartStatus.FAILED, detail=reason
    )
    inputs = replace(_inputs(config, _snapshot()), agents=replace(_summary(), parts=(failed,)))
    [notice] = build_run_report(inputs, ()).agent_notices
    assert notice.detail == reason


def test_the_header_shows_the_runs_duration_once_it_finished(config: ProgramConfig) -> None:
    inputs = _inputs(config, _snapshot())
    assert build_run_report(inputs, ()).duration is None
    finished = inputs.record.created_at + timedelta(minutes=2, seconds=5, milliseconds=400)
    record = inputs.record.model_copy(update={"finished_at": finished})
    assert build_run_report(replace(inputs, record=record), ()).duration == "2 min 5 s"
    record = inputs.record.model_copy(
        update={"finished_at": inputs.record.created_at + timedelta(seconds=7)}
    )
    assert build_run_report(replace(inputs, record=record), ()).duration == "7 s"
