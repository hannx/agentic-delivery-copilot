"""Run Report section: Contingency, each drawdown and what consumed it (FR-15).

Shows contingency reserve, used and remaining (facts of the finance step, linked to the
Finance section's source list), the linked and unlinked totals, every drawdown with its
amount and the Work Item, Risk or Dependency it is linked to, and the unlinked drawdowns
under a "Data gap" notice with their data-quality Signals. Every figure is a fact shown
through ``resolve_fact``; this section's source list holds only the contingency step's facts.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

from delivery_contracts.answer_key import SignalCategory
from delivery_contracts.facts import FactRegistry, fact_id
from delivery_contracts.finance import ContingencyDrawdown
from delivery_contracts.signals import FactCitation
from delivery_copilot.domain import contingency
from delivery_copilot.domain.compute_contingency import (
    DATASETS,
    KEY,
    LINKED_ID,
    PROGRAM_SCOPE,
    UNLINKED_ID,
    drawdown_fact_id,
)
from delivery_copilot.domain.facts import ResolvedFact, resolve_fact
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec

ORDER: Final = 400
NOT_COMPUTED_TEXT: Final = "Not computed for this run"
NOT_COMPUTED_PREFIX: Final = "Not computed: "
SIGNALS_NOT_RUN_PREFIX: Final = "Signal check not run: "
NOT_LINKED_TEXT: Final = "Not linked"
NO_DRAWDOWNS_TEXT: Final = "No contingency drawdowns"
OWN_NAMESPACES: Final = ("contingency_drawdown", "contingency_linked", "contingency_unlinked")
"""Namespaces this section's step registers; only their facts go in its source list."""

FINANCE_FIGURES: Final = (
    ("Contingency reserve", "contingency_reserve"),
    ("Contingency used", "contingency_used"),
    ("Contingency remaining", "contingency_remaining"),
)
"""Figures of the finance step, shown here and linked to the Finance section's source list."""
OWN_FIGURES: Final = (
    ("Linked to a Work Item, Risk or Dependency", LINKED_ID),
    ("Not linked (data gap)", UNLINKED_ID),
)


@dataclass(frozen=True)
class SummaryRow:
    """One labelled Program figure; ``fact`` is None when it was not computed for this run."""

    label: str
    fact: ResolvedFact | None


@dataclass(frozen=True)
class DrawdownRow:
    """One drawdown: its amount, week, reason (source text) and what it is linked to."""

    drawdown_id: str
    week: int
    reason: str
    links: tuple[tuple[str, str], ...]
    amount: ResolvedFact


@dataclass(frozen=True)
class SignalRow:
    """An unlinked-drawdown Signal, with the facts it cites."""

    signal_id: str
    level: str
    description: str
    facts: tuple[ResolvedFact, ...]


class _Shown:
    """Resolves facts for the page and remembers this step's own facts, for the source list."""

    def __init__(self, registry: FactRegistry) -> None:
        self.registry = registry
        self.own: dict[str, ResolvedFact] = {}

    def resolve(self, identifier: str) -> ResolvedFact | None:
        if identifier not in self.registry:
            return None
        resolved = resolve_fact(self.registry, identifier)
        if identifier.split(".", 1)[0] in OWN_NAMESPACES:
            self.own.setdefault(identifier, resolved)
        return resolved

    def sources(self) -> tuple[ResolvedFact, ...]:
        """Every own fact shown and every own fact it was derived from."""
        for fact in tuple(self.own.values()):
            for identifier in fact.derived_from:  # drawdown facts, which derive from none
                self.resolve(identifier)
        return tuple(self.own.values())


def _drawdowns(inputs: ReportInputs) -> tuple[ContingencyDrawdown, ...]:
    result = inputs.snapshot.datasets.get("contingency_drawdowns")
    if result is None:
        return ()
    return tuple(record for record in result.valid if isinstance(record, ContingencyDrawdown))


def _drawdown_rows(shown: _Shown, inputs: ReportInputs) -> tuple[DrawdownRow, ...]:
    rows: list[DrawdownRow] = []
    for drawdown in _drawdowns(inputs):
        amount = shown.resolve(drawdown_fact_id(drawdown.drawdown_id))
        if amount is None:
            continue
        rows.append(
            DrawdownRow(
                drawdown_id=drawdown.drawdown_id,
                week=drawdown.week,
                reason=drawdown.reason,
                links=contingency.links(drawdown),
                amount=amount,
            )
        )
    return tuple(rows)


def _signal_rows(shown: _Shown, inputs: ReportInputs) -> tuple[SignalRow, ...]:
    rows: list[SignalRow] = []
    for signal in inputs.computed.signals:
        if signal.category is not SignalCategory.DATA_QUALITY or not signal.anchors.drawdown_ids:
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
        "summary_rows": (),
        "drawdown_rows": (),
        "gap_rows": (),
        "signals": (),
        "sources": (),
        "not_computed_text": NOT_COMPUTED_TEXT,
        "not_linked_text": NOT_LINKED_TEXT,
        "no_drawdowns_text": NO_DRAWDOWNS_TEXT,
    }


def _build(inputs: ReportInputs) -> SectionData:
    computed = inputs.computed
    failure = computed.failure_of(KEY)
    if failure is not None and failure.status != "signals_failed":
        return _empty(f"{NOT_COMPUTED_PREFIX}{failure.reason}")
    if UNLINKED_ID not in computed.registry:
        return _empty(NOT_COMPUTED_TEXT)
    shown = _Shown(computed.registry)
    summary = tuple(
        SummaryRow(label=label, fact=shown.resolve(fact_id(namespace, *PROGRAM_SCOPE)))
        for label, namespace in FINANCE_FIGURES
    ) + tuple(SummaryRow(label=label, fact=shown.resolve(name)) for label, name in OWN_FIGURES)
    rows = _drawdown_rows(shown, inputs)
    return {
        "message": None,
        "note": None if failure is None else f"{SIGNALS_NOT_RUN_PREFIX}{failure.reason}",
        "summary_rows": summary,
        "drawdown_rows": rows,
        "gap_rows": tuple(row for row in rows if not row.links),
        "signals": _signal_rows(shown, inputs),
        "sources": shown.sources(),
        "not_computed_text": NOT_COMPUTED_TEXT,
        "not_linked_text": NOT_LINKED_TEXT,
        "no_drawdowns_text": NO_DRAWDOWNS_TEXT,
    }


SECTION: Final = SectionSpec(
    key=KEY,
    title="Contingency",
    order=ORDER,
    datasets=(*DATASETS, "contingency_reserve"),
    build=_build,
)
"""The Contingency section, discovered by its module name."""
