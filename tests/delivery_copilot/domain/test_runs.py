"""Run IDs, data gaps, the loaded week and the run record (AD-14, NFR-4, NFR-5)."""

from __future__ import annotations

import hashlib
import json
import tomllib
from datetime import UTC, date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic import ValidationError

from delivery_contracts.boundary import validate_records
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program import Program, Workstream
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.source import SourceOperation
from delivery_copilot.domain.agent_run import AgentPartResult, AgentPartStatus, AgentRunSummary
from delivery_copilot.domain.errors import (
    CopilotError,
    InvalidRequestError,
    ProgramConfigError,
    RunFolderExistsError,
    SourceUnavailableError,
    UnknownProgramError,
    WeekOutOfRangeError,
)
from delivery_copilot.domain.runs import (
    AgentBudgetRecord,
    DatasetLoad,
    GapReason,
    PackContext,
    RunRecord,
    SourceGap,
    WeekSnapshot,
    config_fingerprint,
    make_run_id,
)
from delivery_copilot.domain.tracing import RunCost, Usage

NOW = datetime(2026, 11, 27, 9, 5, 7, tzinfo=UTC)


@pytest.fixture
def config(repo_root: Path) -> ProgramConfig:
    with (repo_root / "config" / "programs" / "PRG-ERP.toml").open("rb") as file:
        return ProgramConfig.model_validate(tomllib.load(file))


def test_run_id_is_padded_week_and_utc_timestamp() -> None:
    assert make_run_id(3, NOW) == "03-20261127T090507Z"
    assert make_run_id(10, NOW) == "10-20261127T090507Z"


def test_run_id_converts_to_utc() -> None:
    plus_two = NOW.astimezone(timezone(timedelta(hours=2)))
    assert make_run_id(3, plus_two) == "03-20261127T090507Z"


def test_run_id_refuses_naive_time_and_bad_weeks() -> None:
    with pytest.raises(ValueError, match="timezone"):
        make_run_id(3, NOW.replace(tzinfo=None))
    with pytest.raises(ValueError, match="week"):
        make_run_id(0, NOW)


@pytest.mark.parametrize(
    "error",
    [
        ProgramConfigError,
        InvalidRequestError,
        UnknownProgramError,
        WeekOutOfRangeError,
        SourceUnavailableError,
        RunFolderExistsError,
    ],
)
def test_every_run_error_is_a_copilot_error(error: type[Exception]) -> None:
    assert issubclass(error, CopilotError)


def test_gap_reasons_are_fixed_texts() -> None:
    gap = SourceGap(
        operation=SourceOperation.GET_FINANCE,
        datasets=("contract", "rate_card"),
        reason=GapReason.ERROR_REPLY,
    )
    assert gap.model_dump(mode="json") == {
        "operation": "get_finance",
        "datasets": ["contract", "rate_card"],
        "reason": "the source returned an error",
    }
    with pytest.raises(ValidationError):
        SourceGap.model_validate(
            {"operation": "get_finance", "datasets": ["contract"], "reason": "free text"}
        )


def _snapshot() -> WeekSnapshot:
    valid = {"workstream_id": "WS-FIN", "program_id": "PRG-ERP", "name": "Finance"}
    result = validate_records(Workstream, [valid, {"name": 3}], source="workstreams")
    gap = SourceGap(
        operation=SourceOperation.GET_TRANSCRIPTS,
        datasets=("transcripts",),
        reason=GapReason.TIMEOUT,
    )
    return WeekSnapshot(program_id="PRG-ERP", week=3, datasets={"workstreams": result}, gaps=(gap,))


def test_snapshot_counts_valid_and_quarantined_records_per_dataset() -> None:
    snapshot = _snapshot()
    assert snapshot.dataset_loads() == (
        DatasetLoad(name="workstreams", valid_count=1, quarantined_count=1),
    )
    assert snapshot.quarantined_count == 1


def test_run_record_from_snapshot_holds_request_counts_and_gaps(config: ProgramConfig) -> None:
    snapshot = _snapshot()
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z",
        snapshot=snapshot,
        request="Weekly cut",
        created_at=NOW,
        config=config,
    )
    assert record.status == "review"
    assert record.program_id == "PRG-ERP"
    assert record.week == 3
    assert record.request == "Weekly cut"
    assert record.datasets == snapshot.dataset_loads()
    assert record.gaps == snapshot.gaps
    dumped = record.model_dump(mode="json")
    assert dumped["created_at"] == "2026-11-27T09:05:07Z"
    assert dumped["gaps"][0]["reason"] == "the source did not answer in time"


def test_run_record_refuses_path_shaped_ids(config: ProgramConfig) -> None:
    with pytest.raises(ValidationError):
        RunRecord.from_snapshot(
            run_id="../03", snapshot=_snapshot(), request=None, created_at=NOW, config=config
        )


def test_disabled_gap_reason_is_a_fixed_text() -> None:
    assert GapReason.DISABLED.value == "the source is turned off for this run"


def test_config_fingerprint_is_the_sha256_of_the_canonical_json(config: ProgramConfig) -> None:
    canonical = json.dumps(
        config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    assert config_fingerprint(config) == hashlib.sha256(canonical.encode()).hexdigest()


def test_config_fingerprint_changes_with_any_setting(config: ProgramConfig) -> None:
    source = config.source.model_copy(
        update={"disabled_operations": (SourceOperation.GET_TRANSCRIPTS,)}
    )
    changed = config.model_copy(update={"sources": (source,)})
    assert config_fingerprint(changed) != config_fingerprint(config)
    assert len(config_fingerprint(config)) == 64


def test_run_record_holds_the_effective_source_and_config_fingerprint(
    config: ProgramConfig,
) -> None:
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z",
        snapshot=_snapshot(),
        request=None,
        created_at=NOW,
        config=config,
    )
    assert record.source == config.source
    assert record.config_sha256 == config_fingerprint(config)
    dumped = record.model_dump(mode="json")
    assert dumped["source"] == {
        "kind": "mcp_stdio",
        "module": "mcp_delivery_data.server",
        "args": ["--seed", "42"],
        "timeout_seconds": 30.0,
        "disabled_operations": [],
    }


# --- agent budget (Story 3.2) ---


def _summary(cost: str = "1.2", without: int = 0) -> AgentRunSummary:
    return AgentRunSummary(
        max_budget_usd=Decimal(1),
        cost=RunCost(
            calls=2,
            calls_without_cost=without,
            usage=Usage(input_tokens=200, output_tokens=100),
            cost_usd=Decimal(cost),
        ),
        parts=(
            AgentPartResult("risk", AgentRole.RISK_ANALYST, AgentPartStatus.COMPLETED),
            AgentPartResult("scope", AgentRole.SCOPE_ANALYST, AgentPartStatus.NOT_RUN),
        ),
    )


def test_agent_budget_record_holds_cap_cost_tokens_and_incomplete_parts() -> None:
    record = AgentBudgetRecord.from_summary(_summary())
    assert record == AgentBudgetRecord(
        max_budget_usd=Decimal(1),
        cost_usd=Decimal("1.2"),
        calls=2,
        calls_without_cost=0,
        input_tokens=200,
        output_tokens=100,
        total_tokens=300,
        incomplete_parts=("scope",),
    )


def test_agent_budget_cost_is_none_when_a_call_reported_no_cost() -> None:
    assert AgentBudgetRecord.from_summary(_summary(without=1)).cost_usd is None


def test_run_record_has_no_agent_budget_by_default_and_round_trips_one(
    config: ProgramConfig,
) -> None:
    record = RunRecord.from_snapshot(
        run_id="03-20261127T090507Z",
        snapshot=_snapshot(),
        request=None,
        created_at=NOW,
        config=config,
    )
    assert record.agent_budget is None
    with_budget = record.model_copy(
        update={"agent_budget": AgentBudgetRecord.from_summary(_summary())}
    )
    assert RunRecord.model_validate_json(with_budget.model_dump_json()) == with_budget


def test_the_pack_context_counts_the_meeting_from_the_last_day_of_the_week(
    config: ProgramConfig,
) -> None:
    program = Program(program_id="PRG-ERP", name="Test", start_date=date(2026, 3, 2), weeks=10)
    context = PackContext.of_week(program, 5, config)
    assert context.program_name == "Test"
    assert context.as_of == date(2026, 4, 5)  # the Sunday of week 5
    assert context.meeting_date == date(2026, 4, 8)
    steerco = config.steerco.model_copy(update={"meeting_days_after_week_end": 5})
    later = config.model_copy(update={"steerco": steerco})
    assert PackContext.of_week(program, 5, later).meeting_date == date(2026, 4, 10)
