"""The Run Report view: what the DM's page shows, built by code from the run (FR-17, NFR-4).

The view is pure data: a header (Program, week, run ID, created time, duration, request,
labels), one data-gap notice per source operation that had a gap or quarantined records, one
missing-analysis notice per agent step that did not complete or part missing from the SteerCo
Pack, the report sections in order, and the run cost. A renderer turns it into a page; it
never computes.

Sections are discovered, not listed: each is a domain module ``report_section_<key>.py``
exposing ``SECTION`` (a :class:`SectionSpec`), with a template partial named after the key.
A section declares the source datasets it reads, so a gap in one of them marks it incomplete.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import TYPE_CHECKING, Final, Literal

from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.model_roles import AgentRole
from delivery_contracts.program import Program
from delivery_contracts.program_config import ProgramConfig
from delivery_contracts.source import (
    DATASET_MODELS,
    OPERATION_DATASETS,
    WEEK_OPERATIONS,
    SourceOperation,
)
from delivery_copilot.domain.agent_run import AgentRunSummary, format_budget_line
from delivery_copilot.domain.compute import ComputeResult
from delivery_copilot.domain.errors import RunReportSectionError
from delivery_copilot.domain.history import RunHistory
from delivery_copilot.domain.runs import RunRecord, WeekSnapshot
from delivery_copilot.domain.tracing import RunCost

if TYPE_CHECKING:
    from delivery_copilot.domain.overrides import RunReview
    from delivery_copilot.domain.run_pack import RunPack
    from delivery_copilot.domain.run_signals import RunSignals

SECTION_KEY_PATTERN: Final = r"^[a-z][a-z0-9_]*$"
"""A section key: lowercase code name, also the module suffix and the partial's file name."""
_SECTION_KEY: Final = re.compile(SECTION_KEY_PATTERN)

SYNTHETIC_LABEL: Final = "Synthetic data, fictional company"
AUDIENCE_LABEL: Final = "For the DM only"
NO_GAPS_TEXT: Final = "No data gaps: every source loaded in full."
NO_SECTION_TEXT: Final = "No report section uses this data yet"
INCOMPLETE_TEXT: Final = "Incomplete: see data-gap notice"
PHASE_2_TEXT: Final = "Phase 2: not collected yet"
AGENT_NOTICES_TITLE: Final = "Data-gap notice: missing analysis"
CREATED_AT_FORMAT: Final = "%Y-%m-%d %H:%M:%S UTC"
SECONDS_PER_MINUTE: Final = 60
COST_QUANTUM: Final = Decimal("0.0001")
"""Run cost is shown in US dollars to four decimal places."""

OPERATION_LABELS: Final[Mapping[SourceOperation, str]] = {
    SourceOperation.GET_PROGRAM: "Program",
    SourceOperation.GET_WORK_ITEMS: "Work Items",
    SourceOperation.GET_STAFFING: "Staffing",
    SourceOperation.GET_FINANCE: "Finance",
    SourceOperation.GET_CONTEXT: "Context",
    SourceOperation.GET_TRANSCRIPTS: "Transcripts",
}
"""How the page names each week operation of the source."""

SectionData = Mapping[str, object]
"""What a section's partial renders; values are data, never template text."""


@dataclass(frozen=True)
class ReportInputs:
    """Everything a section may read: run record, loaded week, config, cost and computed facts."""

    record: RunRecord
    snapshot: WeekSnapshot
    config: ProgramConfig
    run_cost: RunCost
    computed: ComputeResult = field(default_factory=ComputeResult.empty)
    """The run's Fact Registry, code Signals and compute failures."""
    history: RunHistory = field(default_factory=RunHistory)
    """The previous final week and this run's Signals with status (new, ongoing, closed)."""
    agents: AgentRunSummary | None = None
    """The run's agent steps, spend cap and cost; None when the run had no agent steps."""
    error_log: tuple[ErrorLogEntry, ...] = ()
    """The Error Log entries written during this run, in order."""
    run_signals: RunSignals | None = None
    """The run's merged Signals with their final IDs (Story 3.8); built from the other
    inputs when None (see ``run_signals_of``)."""
    review: RunReview | None = None
    """The run's Review Items and Overrides: own, carried from the previous final week and
    lapsed (Story 5.1); the Overrides section shows the run's own items when None."""
    pack: RunPack | None = None
    """The outcome of drafting the run's SteerCo Pack (Story 5.7); None when none was asked."""


@dataclass(frozen=True)
class SectionSpec:
    """A Run Report section: its key, title, place, the datasets it reads and its builder.

    Attributes:
        key: Code name; the module is ``report_section_<key>`` and the partial
            ``sections/<key>.html.j2``.
        title: Heading shown on the page.
        order: Place on the page; lower comes first (numbers are reserved per story).
        datasets: Source datasets the section reads.
        build: Returns the section's data from the run's inputs.
    """

    key: str
    title: str
    order: int
    datasets: tuple[str, ...]
    build: Callable[[ReportInputs], SectionData]

    def __post_init__(self) -> None:
        """Refuse a bad key, a blank title or an unknown dataset."""
        if not _SECTION_KEY.fullmatch(self.key):
            msg = f"section key {self.key!r} must match {SECTION_KEY_PATTERN}"
            raise RunReportSectionError(msg)
        if not self.title.strip():
            msg = f"section {self.key} needs a title"
            raise RunReportSectionError(msg)
        unknown = [name for name in self.datasets if name not in DATASET_MODELS]
        if unknown:
            msg = f"section {self.key} names unknown datasets: {', '.join(unknown)}"
            raise RunReportSectionError(msg)


@dataclass(frozen=True)
class ReportSection:
    """One built section: its spec's identity, whether a gap touches it, and its data."""

    key: str
    title: str
    order: int
    datasets: tuple[str, ...]
    incomplete: bool
    data: SectionData


@dataclass(frozen=True)
class DataGapNotice:
    """What is missing or partial from one source operation, and which sections it touches.

    Attributes:
        label: The operation's page name, e.g. ``Transcripts``.
        operation: The operation name, e.g. ``get_transcripts``.
        status: ``missing`` if any dataset is a gap, else ``partial`` (quarantined records).
        reasons: Fixed gap reasons, each once; empty when only records were quarantined.
        datasets: The datasets with a gap or quarantined records, in interface order.
        quarantined_count: Records of the operation's datasets that were quarantined.
        affected_sections: Titles of sections reading any of ``datasets``, in page order.
    """

    label: str
    operation: str
    status: Literal["missing", "partial"]
    reasons: tuple[str, ...]
    datasets: tuple[str, ...]
    quarantined_count: int
    affected_sections: tuple[str, ...]


@dataclass(frozen=True)
class AgentNotice:
    """An agent step that did not complete: its part, role and a fixed status text.

    ``label`` names the missing analysis, e.g. ``Finance analysis``; ``detail`` is why a
    failed call failed, in the model runtime's words as the adapter redacted them.
    """

    part: str
    role: str
    status: str
    label: str = ""
    detail: str | None = None


def analysis_label(part: str) -> str:
    """The page name of the analysis an agent step does: ``Finance analysis``."""
    return f"{part[:1].upper()}{part[1:]} analysis"


def format_duration(created_at: datetime, finished_at: datetime | None) -> str | None:
    """The run's duration in whole seconds (``2 min 5 s``); None while it has not finished."""
    if finished_at is None:
        return None
    seconds = max(int((finished_at - created_at).total_seconds()), 0)
    minutes, rest = divmod(seconds, SECONDS_PER_MINUTE)
    return f"{minutes} min {rest} s" if minutes else f"{rest} s"


@dataclass(frozen=True)
class RunReport:
    """The whole Run Report page as data."""

    program_id: str
    program_name: str | None
    week: int
    run_id: str
    created_at: str
    request: str | None
    notices: tuple[DataGapNotice, ...]
    sections: tuple[ReportSection, ...]
    run_cost: str
    synthetic_label: str = SYNTHETIC_LABEL
    audience_label: str = AUDIENCE_LABEL
    no_gaps_text: str = NO_GAPS_TEXT
    no_section_text: str = NO_SECTION_TEXT
    incomplete_text: str = INCOMPLETE_TEXT
    agent_notices: tuple[AgentNotice, ...] = ()
    budget_line: str | None = None
    """Spend cap, cost and tokens of the agent steps; None when the run had none."""
    agent_notices_title: str = AGENT_NOTICES_TITLE
    duration: str | None = None
    """How long the run took, from its start to its merged Signals; None if unknown."""


def format_run_cost(cost: RunCost) -> str:
    """Return the run cost line; the only place the cost is rounded (half up, 4 places)."""
    if cost.calls == 0:
        return "No agent calls (code-only run): USD 0.0000"
    if cost.calls_without_cost:
        return f"Not traced: {cost.calls_without_cost} of {cost.calls} agent calls reported no cost"
    amount = cost.cost_usd.quantize(COST_QUANTUM, rounding=ROUND_HALF_UP)
    calls = "agent call" if cost.calls == 1 else "agent calls"
    return f"USD {amount}, {cost.calls} {calls}, {cost.usage.total_tokens} tokens"


def _ordered(sections: Iterable[SectionSpec]) -> tuple[SectionSpec, ...]:
    ordered = tuple(sorted(sections, key=lambda spec: (spec.order, spec.key)))
    keys = [spec.key for spec in ordered]
    duplicates = sorted({key for key in keys if keys.count(key) > 1})
    if duplicates:
        msg = f"duplicate section keys: {', '.join(duplicates)}"
        raise RunReportSectionError(msg)
    return ordered


def _operation_notice(
    operation: SourceOperation, snapshot: WeekSnapshot, sections: Sequence[SectionSpec]
) -> DataGapNotice | None:
    gaps = [gap for gap in snapshot.gaps if gap.operation is operation]
    gap_datasets = {name for gap in gaps for name in gap.datasets}
    quarantined = {
        name: result.quarantined_count
        for name in OPERATION_DATASETS[operation]
        if (result := snapshot.datasets.get(name)) is not None and result.quarantined_count
    }
    if not gaps and not quarantined:
        return None
    datasets = tuple(
        name
        for name in OPERATION_DATASETS[operation]
        if name in gap_datasets or name in quarantined
    )
    return DataGapNotice(
        label=OPERATION_LABELS[operation],
        operation=operation.value,
        status="missing" if gaps else "partial",
        reasons=tuple(dict.fromkeys(gap.reason.value for gap in gaps)),
        datasets=datasets,
        quarantined_count=sum(quarantined.values()),
        affected_sections=tuple(
            spec.title for spec in _ordered(sections) if set(spec.datasets) & set(datasets)
        ),
    )


def data_gap_notices(
    snapshot: WeekSnapshot, sections: Sequence[SectionSpec]
) -> tuple[DataGapNotice, ...]:
    """Return one notice per week operation with a gap or quarantined records, in order."""
    notices = (_operation_notice(operation, snapshot, sections) for operation in WEEK_OPERATIONS)
    return tuple(notice for notice in notices if notice is not None)


def _program_name(snapshot: WeekSnapshot) -> str | None:
    result = snapshot.datasets.get("program")
    if result is None:
        return None
    programs = [record for record in result.valid if isinstance(record, Program)]
    return programs[0].name if programs else None


def _agent_notices(inputs: ReportInputs) -> tuple[AgentNotice, ...]:
    """One notice per incomplete agent step, then one per part missing from the pack."""
    steps = () if inputs.agents is None else inputs.agents.incomplete_parts
    missing = () if inputs.pack is None else inputs.pack.notices
    return (
        *(
            AgentNotice(
                part=part.part,
                role=part.role.value,
                status=part.status_text,
                label=analysis_label(part.part),
                detail=part.detail,
            )
            for part in steps
        ),
        *(
            AgentNotice(
                part="pack",
                role=AgentRole.PACK_WRITER.value,
                status=notice.status,
                label=notice.what,
                detail=notice.detail,
            )
            for notice in missing
        ),
    )


def build_run_report(inputs: ReportInputs, sections: Sequence[SectionSpec]) -> RunReport:
    """Return the Run Report of a run from its inputs and the report sections.

    Raises:
        RunReportSectionError: If two sections share a key.
    """
    specs = _ordered(sections)
    notices = data_gap_notices(inputs.snapshot, specs)
    gap_datasets = {name for notice in notices for name in notice.datasets}
    record = inputs.record
    return RunReport(
        program_id=record.program_id,
        program_name=_program_name(inputs.snapshot),
        week=record.week,
        run_id=record.run_id,
        created_at=record.created_at.astimezone(UTC).strftime(CREATED_AT_FORMAT),
        request=record.request,
        notices=notices,
        sections=tuple(
            ReportSection(
                key=spec.key,
                title=spec.title,
                order=spec.order,
                datasets=spec.datasets,
                incomplete=bool(set(spec.datasets) & gap_datasets),
                data=spec.build(inputs),
            )
            for spec in specs
        ),
        run_cost=format_run_cost(inputs.run_cost),
        agent_notices=_agent_notices(inputs),
        budget_line=None if inputs.agents is None else format_budget_line(inputs.agents),
        duration=format_duration(record.created_at, record.finished_at),
    )
