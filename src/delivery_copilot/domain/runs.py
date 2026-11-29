"""Run identity, data gaps, the loaded week and the run record (AD-14, NFR-4, NFR-5)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Final, Literal

from pydantic import AwareDatetime, Field

from delivery_contracts.base import ContractModel, Text, Week
from delivery_contracts.boundary import ValidationResult
from delivery_contracts.program_config import ProgramConfig, SimpleName, SourceConfig
from delivery_contracts.source import SourceOperation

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
