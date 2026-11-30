"""Run Report section: Finance, Margin vs Plan, burn, forecast and Milestone exposure (FR-13).

Every figure is a fact from the run's Fact Registry, shown through ``resolve_fact`` and
linked to its entry in the section's source list, which names the source records it was
computed from and the facts it was derived from. A figure that is not defined yet (no
Earned Value, no Planned Value) shows "Not defined yet". When the finance compute step was
skipped or its facts failed, the section says why and shows no figures; when only its
Signal check failed, the figures are shown with a one-line note.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.answer_key import SignalCategory
from delivery_contracts.context import Milestone
from delivery_contracts.facts import FactRegistry, fact_id
from delivery_contracts.signals import FactCitation
from delivery_copilot.domain.compute_finance import (
    DATASETS,
    KEY,
    PROGRAM_SCOPE,
    milestone_scope,
    workstream_scope,
)
from delivery_copilot.domain.facts import ResolvedFact, resolve_fact
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

ORDER: Final = 200
NOT_DEFINED_TEXT: Final = "Not defined yet"
NO_TERM_TEXT: Final = "No such term in the contract"
NOT_COMPUTED_TEXT: Final = "Not computed for this run"
NOT_COMPUTED_PREFIX: Final = "Not computed: "
SIGNALS_NOT_RUN_PREFIX: Final = "Signal check not run: "

PROGRAM_FIGURES: Final = (
    ("Margin vs Plan", "margin_vs_plan"),
    ("Forecast margin", "forecast_margin"),
    ("Planned margin", "planned_margin"),
    ("Forecast at completion (EAC)", "eac"),
    ("Budget", "budget"),
    ("Planned Value to date", "planned_value"),
    ("Earned Value", "earned_value"),
    ("Actual Cost", "actual_cost"),
    ("Contract value", "contract_value"),
    ("Approved Change Requests", "approved_change_requests"),
    ("Contingency reserve", "contingency_reserve"),
    ("Contingency used", "contingency_used"),
    ("Contingency remaining", "contingency_remaining"),
    ("Penalty exposure", "penalty_exposure"),
    ("Bonus at risk", "bonus_at_risk"),
)
"""Program rows, in page order: label and fact namespace."""


@dataclass(frozen=True)
class FigureRow:
    """One labelled Program figure; ``fact`` is None when it is not defined yet."""

    label: str
    fact: ResolvedFact | None


@dataclass(frozen=True)
class WorkstreamRow:
    """One Workstream's figures; a None figure is not defined yet."""

    workstream_id: str
    name: str
    budget: ResolvedFact | None
    planned_value: ResolvedFact | None
    earned_value: ResolvedFact | None
    actual_cost: ResolvedFact | None
    burn_vs_plan: ResolvedFact | None
    eac: ResolvedFact | None


@dataclass(frozen=True)
class MilestoneRow:
    """One Milestone's exposure; None where the contract sets no such term."""

    milestone_id: str
    name: str
    penalty: ResolvedFact | None
    bonus: ResolvedFact | None


@dataclass(frozen=True)
class SignalRow:
    """A code Signal raised from the finance facts, with the facts it cites."""

    signal_id: str
    level: str
    description: str
    facts: tuple[ResolvedFact, ...]


class _Shown:
    """Resolves facts for the page and remembers each one shown, for the source list."""

    def __init__(self, registry: FactRegistry) -> None:
        self.registry = registry
        self.facts: dict[str, ResolvedFact] = {}

    def get(self, namespace: str, scope: tuple[str, ...]) -> ResolvedFact | None:
        return self.resolve(fact_id(namespace, *scope))

    def resolve(self, identifier: str) -> ResolvedFact | None:
        if identifier not in self.registry:
            return None
        resolved = resolve_fact(self.registry, identifier)
        self.facts.setdefault(identifier, resolved)
        return resolved

    def sources(self) -> tuple[ResolvedFact, ...]:
        """Every shown fact and, transitively, every fact it was derived from."""
        pending = list(self.facts.values())
        while pending:
            for identifier in pending.pop().derived_from:
                if identifier not in self.facts:  # the registry holds every derived-from fact
                    resolved = resolve_fact(self.registry, identifier)
                    self.facts[identifier] = resolved
                    pending.append(resolved)
        return tuple(self.facts.values())


def _workstream_row(shown: _Shown, workstream_id: str, name: str) -> WorkstreamRow:
    scope = workstream_scope(workstream_id)
    return WorkstreamRow(
        workstream_id=workstream_id,
        name=name,
        budget=shown.get("budget", scope),
        planned_value=shown.get("planned_value", scope),
        earned_value=shown.get("earned_value", scope),
        actual_cost=shown.get("actual_cost", scope),
        burn_vs_plan=shown.get("burn_vs_plan", scope),
        eac=shown.get("eac", scope),
    )


def _milestones(inputs: ReportInputs) -> tuple[Milestone, ...]:
    result = inputs.snapshot.datasets.get("milestones")
    if result is None:
        return ()
    return tuple(record for record in result.valid if isinstance(record, Milestone))


def _milestone_rows(shown: _Shown, inputs: ReportInputs) -> tuple[MilestoneRow, ...]:
    rows = (
        MilestoneRow(
            milestone_id=milestone.milestone_id,
            name=milestone.name,
            penalty=shown.get("penalty_exposure", milestone_scope(milestone.milestone_id)),
            bonus=shown.get("bonus_at_risk", milestone_scope(milestone.milestone_id)),
        )
        for milestone in _milestones(inputs)
    )
    return tuple(row for row in rows if row.penalty is not None or row.bonus is not None)


def _signal_rows(shown: _Shown, inputs: ReportInputs) -> tuple[SignalRow, ...]:
    rows: list[SignalRow] = []
    for signal in inputs.computed.signals:
        if signal.category is not SignalCategory.SYSTEMIC_OVERSPEND:
            continue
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


def _empty(message: str) -> SectionData:
    return {
        "message": message,
        "note": None,
        "program_rows": (),
        "workstream_rows": (),
        "milestone_rows": (),
        "signals": (),
        "sources": (),
        "not_defined_text": NOT_DEFINED_TEXT,
        "no_term_text": NO_TERM_TEXT,
    }


def _build(inputs: ReportInputs) -> SectionData:
    computed = inputs.computed
    failure = computed.failure_of(KEY)
    if failure is not None and failure.status != "signals_failed":
        return _empty(f"{NOT_COMPUTED_PREFIX}{failure.reason}")
    if fact_id("budget", *PROGRAM_SCOPE) not in computed.registry:
        return _empty(NOT_COMPUTED_TEXT)
    shown = _Shown(computed.registry)
    program_rows = tuple(
        FigureRow(label=label, fact=shown.get(namespace, PROGRAM_SCOPE))
        for label, namespace in PROGRAM_FIGURES
    )
    workstream_rows = tuple(
        _workstream_row(shown, workstream.workstream_id, workstream.name)
        for workstream in inputs.config.workstreams
    )
    return {
        "message": None,
        "note": None if failure is None else f"{SIGNALS_NOT_RUN_PREFIX}{failure.reason}",
        "program_rows": program_rows,
        "workstream_rows": workstream_rows,
        "milestone_rows": _milestone_rows(shown, inputs),
        "signals": _signal_rows(shown, inputs),
        "sources": shown.sources(),
        "not_defined_text": NOT_DEFINED_TEXT,
        "no_term_text": NO_TERM_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY,
    title="Finance",
    order=ORDER,
    datasets=DATASETS,
    build=_build,
)
"""The Finance section, discovered by its module name."""
