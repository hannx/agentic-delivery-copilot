"""Run identity, data gaps, the loaded week and the run record (AD-14, NFR-4, NFR-5)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Final, Literal

from pydantic import AwareDatetime, Field

from delivery_contracts.base import ContractModel, NonNegativeMoney, PositiveMoney, Text, Week
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig, SimpleName, SourceConfig
from delivery_contracts.source import SourceOperation
from delivery_copilot.domain.agent_run import AgentRunSummary

RUN_TIMESTAMP_FORMAT: Final = "%Y%m%dT%H%M%SZ"
"""UTC timestamp part of a run ID, to the second."""


def make_run_id(week: int, now: datetime) -> str:
    """Return the run ID ``<week:02d>-<UTC timestamp>`` for a run started at ``now``.

    Raises:
        ValueError: If ``week`` is below 1 or ``now`` has no timezone.
    """
    if week < 1:
        msg = f"week must be 1 or more, got {week}"
        raise ValueError(msg)
    if now.tzinfo is None or now.utcoffset() is None:
        msg = "now must carry a timezone"
        raise ValueError(msg)
    return f"{week:02d}-{now.astimezone(UTC).strftime(RUN_TIMESTAMP_FORMAT)}"


class GapReason(StrEnum):
    """Why part of a week could not be loaded; fixed texts, never source text."""

    ERROR_REPLY = "the source returned an error"
    TIMEOUT = "the source did not answer in time"
    CONNECTION = "the source could not be reached"
    MISSING_DATASET = "the reply did not hold this dataset"
    NOT_A_LIST = "the dataset was not a list of records"
    DISABLED = "the source is turned off for this run"


def config_fingerprint(config: ProgramConfig) -> str:
    """Return the SHA-256 hex digest of ``config``'s canonical JSON (sorted keys, no spaces)."""
    canonical = json.dumps(
        config.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


class SourceGap(ContractModel):
    """Part of the week that is missing: which operation, which datasets, and why (NFR-4)."""

    operation: SourceOperation
    datasets: Annotated[tuple[Text, ...], Field(min_length=1)]
    reason: GapReason


class DatasetLoad(ContractModel):
    """How many records of one dataset became models and how many were quarantined."""

    name: Text
    valid_count: Annotated[int, Field(ge=0)]
    quarantined_count: Annotated[int, Field(ge=0)]


@dataclass(frozen=True)
class WeekSnapshot:
    """One Program week as loaded from the source: validated datasets and data gaps."""

    program_id: str
    week: int
    datasets: Mapping[str, ValidationResult[ContractModel]]
    gaps: tuple[SourceGap, ...]

    def dataset_loads(self) -> tuple[DatasetLoad, ...]:
        """Return the valid and quarantined counts of every loaded dataset, by name."""
        return tuple(
            DatasetLoad(
                name=name,
                valid_count=result.valid_count,
                quarantined_count=result.quarantined_count,
            )
            for name, result in sorted(self.datasets.items())
        )

    @property
    def quarantined_count(self) -> int:
        """Number of quarantined records across all datasets."""
        return sum(result.quarantined_count for result in self.datasets.values())


Count = Annotated[int, Field(ge=0)]


class AgentBudgetRecord(ContractModel):
    """The spend cap of a run's agent calls and what they used, from trace data (FR-54).

    ``cost_usd`` is None when a call reported no cost, so the sum would be too low.
    """

    max_budget_usd: PositiveMoney
    cost_usd: NonNegativeMoney | None
    calls: Count
    calls_without_cost: Count
    input_tokens: Count
    output_tokens: Count
    total_tokens: Count
    incomplete_parts: tuple[Text, ...] = ()

    @classmethod
    def from_summary(cls, summary: AgentRunSummary) -> AgentBudgetRecord:
        """Return the budget record of the agent steps in ``summary``."""
        cost = summary.cost
        return cls(
            max_budget_usd=summary.max_budget_usd,
            cost_usd=None if cost.calls_without_cost else cost.cost_usd,
            calls=cost.calls,
            calls_without_cost=cost.calls_without_cost,
            input_tokens=cost.usage.input_tokens,
            output_tokens=cost.usage.output_tokens,
            total_tokens=cost.usage.total_tokens,
            incomplete_parts=tuple(part.part for part in summary.incomplete_parts),
        )


def last_day_of_week(program: Program, week: int) -> date:
    """Return the last day of ``program``'s reporting ``week``; its data is as of that day."""
    return program.start_date + timedelta(weeks=week, days=-1)


class PackContext(ContractModel):
    """What the run's SteerCo Pack shows besides its content: the Program's name and dates.

    Attributes:
        program_name: The Program's name.
        as_of: The last day of the reporting week; the Program data is as of it.
        meeting_date: The SteerCo meeting date, counted from ``as_of`` by the Program config.
    """

    program_name: Text
    as_of: date
    meeting_date: date

    @classmethod
    def of_week(cls, program: Program, week: int, config: ProgramConfig) -> PackContext:
        """Return the pack context of ``program``'s ``week``."""
        as_of = last_day_of_week(program, week)
        days = config.steerco.meeting_days_after_week_end
        return cls(
            program_name=program.name, as_of=as_of, meeting_date=as_of + timedelta(days=days)
        )


class RunRecord(ContractModel):
    """What a run is: identity, request, status and what was loaded (``run.json``)."""

    run_id: SimpleName
    program_id: SimpleName
    week: Week
    request: Text | None
    """The DM's request, stored verbatim and not interpreted (FR-9)."""
    status: Literal["review"] = "review"
    created_at: AwareDatetime
    datasets: tuple[DatasetLoad, ...]
    gaps: tuple[SourceGap, ...]
    source: SourceConfig
    """The effective source config of the run, with any operations turned off for it."""
    config_sha256: Annotated[str, Field(pattern=r"^[0-9a-f]{64}$")]
    """SHA-256 of the effective Program config's canonical JSON."""
    agent_budget: AgentBudgetRecord | None = None
    """Spend cap, cost and tokens of the run's agent steps; None when it ran none."""
    finished_at: AwareDatetime | None = None
    """When the run's pipeline ended (Signals merged, before the page was built); None until
    then. With ``created_at`` it gives the run's duration."""
    pack_context: PackContext | None = None
    """What the run's SteerCo Pack is rebuilt with; None when the run drafted none."""

    @classmethod
    def from_snapshot(  # every part of the record is a keyword
        cls,
        *,
        run_id: str,
        snapshot: WeekSnapshot,
        request: str | None,
        created_at: datetime,
        config: ProgramConfig,
    ) -> RunRecord:
        """Return the record of a run in review that loaded ``snapshot`` with ``config``."""
        return cls(
            run_id=run_id,
            program_id=snapshot.program_id,
            week=snapshot.week,
            request=request,
            created_at=created_at.astimezone(UTC),
            datasets=snapshot.dataset_loads(),
            gaps=snapshot.gaps,
            source=config.source,
            config_sha256=config_fingerprint(config),
        )
