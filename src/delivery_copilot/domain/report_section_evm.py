"""Run Report section: EVM and Earned Schedule for the Program and each Workstream (FR-14).

One table: a row per metric (PV, EV, AC, CV, SV, CPI, SPI, EAC, ETC, Earned Schedule, SV(t),
SPI(t)) and a column per scope, the Program first. Every figure is a fact from the run's
Fact Registry, shown through ``resolve_fact`` and linked to its source list entry. The
section's source list holds only this story's facts: PV, EV, AC and EAC are listed by the
Finance section, so each page anchor stays unique and the links still resolve. The section
also shows the Earned Value crediting rule and the schedule Signals. Variance at completion,
the to-complete index and the burn-extrapolation view are Phase 2.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.answer_key import SignalCategory
from delivery_contracts.facts import FactRegistry, fact_id
from delivery_contracts.signals import FactCitation, Signal
from delivery_copilot.domain.compute_evm import KEY, NAMESPACES, ORDER
from delivery_copilot.domain.compute_finance import DATASETS, PROGRAM_SCOPE, workstream_scope
from delivery_copilot.domain.facts import ResolvedFact, resolve_fact
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

NOT_DEFINED_TEXT: Final = "Not defined yet"
NOT_COMPUTED_TEXT: Final = "Not computed for this run"
NOT_COMPUTED_PREFIX: Final = "Not computed: "
SIGNALS_NOT_RUN_PREFIX: Final = "Signal check not run: "
PHASE_2_NOTE: Final = (
    "Variance at completion, the to-complete performance index and the burn-extrapolation "
    "view come in Phase 2."
)

METRICS: Final = (
    ("Planned Value to date (PV)", "planned_value"),
    ("Earned Value (EV)", "earned_value"),
    ("Actual Cost (AC)", "actual_cost"),
    ("Cost Variance (CV)", "cost_variance"),
    ("Schedule Variance (SV)", "schedule_variance"),
    ("Cost Performance Index (CPI)", "cpi"),
    ("Schedule Performance Index (SPI)", "spi"),
    ("Forecast at completion (EAC)", "eac"),
    ("Estimate to complete (ETC)", "etc"),
    ("Earned Schedule (ES), weeks", "earned_schedule"),
    ("Schedule Variance in time (SV(t))", "schedule_variance_time"),
    ("Schedule Performance Index in time (SPI(t))", "spi_time"),
)
"""Rows, in page order: label and fact namespace."""


@dataclass(frozen=True)
class ScopeColumn:
    """One column of the table: the Program or a Workstream."""

    label: str
    scope: tuple[str, ...]


@dataclass(frozen=True)
class MetricRow:
    """One metric across the scopes; a None figure is not defined yet."""

    label: str
    namespace: str
    facts: tuple[ResolvedFact | None, ...]


@dataclass(frozen=True)
class SignalRow:
    """A schedule Signal raised from the Earned Schedule facts, with the facts it cites."""

    signal_id: str
    level: str
    description: str
    facts: tuple[ResolvedFact, ...]


class _Shown:
    """Resolves facts for the page and remembers each of this story's facts shown."""

    def __init__(self, registry: FactRegistry) -> None:
        self.registry = registry
        self.facts: dict[str, ResolvedFact] = {}

    def resolve(self, identifier: str) -> ResolvedFact | None:
        if identifier not in self.registry:
            return None
        resolved = resolve_fact(self.registry, identifier)
        if identifier.split(".", 1)[0] in NAMESPACES:
            self.facts.setdefault(identifier, resolved)
        return resolved

    def sources(self) -> tuple[ResolvedFact, ...]:
        """Every shown fact of this story, in the order first shown."""
        return tuple(self.facts.values())


def _columns(inputs: ReportInputs) -> tuple[ScopeColumn, ...]:
    program = ScopeColumn(label=f"Program {inputs.config.program_id}", scope=PROGRAM_SCOPE)
    workstreams = (
        ScopeColumn(
            label=f"{workstream.workstream_id} {workstream.name}",
            scope=workstream_scope(workstream.workstream_id),
        )
        for workstream in inputs.config.workstreams
    )
    return (program, *workstreams)


def _is_schedule_signal(signal: Signal) -> bool:
    return signal.category is SignalCategory.RISK_AND_STATUS and any(
        isinstance(citation, FactCitation)
        and citation.fact_id.startswith("schedule_variance_time.")
        for citation in signal.citations
    )


def _signal_rows(shown: _Shown, inputs: ReportInputs) -> tuple[SignalRow, ...]:
    rows: list[SignalRow] = []
    for signal in filter(_is_schedule_signal, inputs.computed.signals):
        cited = (
            shown.resolve(citation.fact_id)
            for citation in signal.citations
            if isinstance(citation, FactCitation)
        )
        rows.append(
            SignalRow(
                signal_id=signal.signal_id,
                level=signal.level.value,
                description=signal.description,
                facts=tuple(fact for fact in cited if fact is not None),
            )
        )
    return tuple(rows)


def _empty(inputs: ReportInputs, message: str) -> SectionData:
    return {
        "message": message,
        "note": None,
        "crediting_rule": inputs.config.earned_value.crediting_rule,
        "columns": (),
        "rows": (),
        "signals": (),
        "sources": (),
        "phase_2_note": PHASE_2_NOTE,
        "not_defined_text": NOT_DEFINED_TEXT,
    }


def _build(inputs: ReportInputs) -> SectionData:
    computed = inputs.computed
    failure = computed.failure_of(KEY)
    if failure is not None and failure.status != "signals_failed":
        return _empty(inputs, f"{NOT_COMPUTED_PREFIX}{failure.reason}")
    if fact_id("cost_variance", *PROGRAM_SCOPE) not in computed.registry:
        return _empty(inputs, NOT_COMPUTED_TEXT)
    shown = _Shown(computed.registry)
    columns = _columns(inputs)
    rows = tuple(
        MetricRow(
            label=label,
            namespace=namespace,
            facts=tuple(shown.resolve(fact_id(namespace, *column.scope)) for column in columns),
        )
        for label, namespace in METRICS
    )
    return {
        "message": None,
        "note": None if failure is None else f"{SIGNALS_NOT_RUN_PREFIX}{failure.reason}",
        "crediting_rule": inputs.config.earned_value.crediting_rule,
        "columns": columns,
        "rows": rows,
        "signals": _signal_rows(shown, inputs),
        "sources": shown.sources(),
        "phase_2_note": PHASE_2_NOTE,
        "not_defined_text": NOT_DEFINED_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY,
    title="EVM and Earned Schedule",
    order=ORDER,
    datasets=DATASETS,
    build=_build,
)
"""The EVM and Earned Schedule section, discovered by its module name."""
