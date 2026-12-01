"""Run Report section: the Finance Analyst's explanations of the numbers (FR-13 to FR-15, G-8).

Built from the ``finance`` part of the run's agent steps. When the step completed and its
output passed both number checks, the section shows each explanation with its topic, basis
label and anchors, every fact token replaced by code with the fact's value from
``resolve_fact`` and linked to its source list; then the analyst's category 7 Signals
(level Low, set by code) under their Signal IDs from the run's merge (:func:`run_signals_of`)
and the source text it suspects of being an injection.
When a check failed, every statement is withheld and the failing checks are named (each is
also in the Error Log); the sources of suspected injections are still listed by their
code-written labels, without the analyst's reasons. When the step did not complete, one
note names its status.

Facts a query tool registered during the call are listed in this section's own source list;
every other fact links to the section of the step that computed it.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final

from delivery_contracts.analyst_output import Statement
from delivery_contracts.answer_key import SignalAnchors
from delivery_contracts.facts import FactRegistry
from delivery_contracts.finance_analyst import FinanceAnalystOutput, FinanceTopic
from delivery_contracts.signals import FactCitation, UtteranceCitation, WorkItemCitation
from delivery_copilot.domain.agent_run import AgentPartStatus
from delivery_copilot.domain.facts import ResolvedFact, fact_anchor, resolve_fact
from delivery_copilot.domain.finance_analyst_inputs import INPUT_DATASETS
from delivery_copilot.domain.finance_analyst_review import FINANCE_PART
from delivery_copilot.domain.number_checks import FactRef, split_fact_tokens
from delivery_copilot.domain.raid_analyst_view import anchor_pairs
from delivery_copilot.domain.run_report import ReportInputs, SectionData, SectionSpec
from delivery_copilot.domain.run_signals import run_signals_of

KEY: Final = "finance_analyst"
ORDER: Final = 450
NOT_RUN_TEXT: Final = "The Finance Analyst did not run in this run."
NOTE_PREFIX: Final = "Finance Analyst: "
NO_OUTPUT_STATUS: Final = "output missing or not a Finance Analyst output"
WITHHELD_PREFIX: Final = (
    "Statements withheld: the Finance Analyst's output failed the number checks "
)
WITHHELD_SUFFIX: Final = ". Each failure is in the Error Log."
NO_EXPLANATION_TEXT: Final = "The Finance Analyst gave no explanation this week."
NOT_VERIFIED_TEXT: Final = "Not yet verified: the verification gate is not built yet (Story 3.9)."
WITHHELD_INJECTIONS_TITLE: Final = (
    "Source text the Finance Analyst suspects of being an injection (reasons withheld)"
)
WHOLE_PROGRAM_TEXT: Final = "Whole Program"
TOPIC_LABELS: Final = {
    FinanceTopic.MARGIN: "Margin",
    FinanceTopic.BURN: "Burn",
    FinanceTopic.EVM: "EVM",
    FinanceTopic.CONTINGENCY: "Contingency",
}
OWN_NAMESPACES: Final = frozenset(
    {
        "uat_blocked_scenarios",
        "sku_count",
        "sku_blocked_scenarios",
        "sku_cumulative_share",
        "pareto_sku_count",
        "pareto_sku_share",
        "pareto_scenario_share",
        "dependency_work_items",
        "dependency_critical_work_items",
        "work_item_logged_hours",
        "work_item_estimate_hours",
        "workstream_logged_hours",
    }
)
"""Query-tool namespaces (Story 6.1): no compute section lists them, so this one does."""


@dataclass(frozen=True)
class ProsePart:
    """A piece of a statement: plain text, or a fact shown by code in place of its token."""

    text: str
    fact: ResolvedFact | None = None


@dataclass(frozen=True)
class CitationView:
    """One Citation as shown: its label and, for a fact, the anchor of its source list."""

    label: str
    anchor: str | None = None
    fact_id: str | None = None


@dataclass(frozen=True)
class StatementRow:
    """A statement with its label, basis, resolved text, Citations and anchors."""

    label: str
    basis: str | None
    parts: tuple[ProsePart, ...]
    citations: tuple[CitationView, ...]
    anchors: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class FinanceAnalystView:
    """Everything the section shows of the Finance Analyst's checked work."""

    explanations: tuple[StatementRow, ...]
    signals: tuple[StatementRow, ...]
    suspected_injections: tuple[StatementRow, ...]
    sources: tuple[ResolvedFact, ...]
    no_explanation_text: str = NO_EXPLANATION_TEXT
    not_verified_text: str = NOT_VERIFIED_TEXT
    whole_program_text: str = WHOLE_PROGRAM_TEXT


def _parts(text: str, registry: FactRegistry) -> tuple[ProsePart, ...]:
    return tuple(
        ProsePart(text=part.fact_id, fact=resolve_fact(registry, part.fact_id))
        if isinstance(part, FactRef)
        else ProsePart(text=part)
        for part in split_fact_tokens(text)
    )


def _citation(citation: FactCitation | WorkItemCitation | UtteranceCitation) -> CitationView:
    if isinstance(citation, FactCitation):
        return CitationView(
            label=citation.fact_id,
            anchor=fact_anchor(citation.fact_id),
            fact_id=citation.fact_id,
        )
    if isinstance(citation, WorkItemCitation):
        return CitationView(label=f"Work Item {citation.work_item_id}")
    return CitationView(
        label=f"Utterance {citation.utterance_id} (Speaker ID {citation.speaker_id})"
    )


def _row(
    label: str, statement: Statement, anchors: SignalAnchors | None, registry: FactRegistry
) -> StatementRow:
    return StatementRow(
        label=label,
        basis=statement.basis.value,
        parts=_parts(statement.text, registry),
        citations=tuple(_citation(citation) for citation in statement.citations),
        anchors=() if anchors is None else anchor_pairs(anchors),
    )


def _own_sources(registry: FactRegistry, rows: Iterable[StatementRow]) -> tuple[ResolvedFact, ...]:
    cited = (c.fact_id for row in rows for c in row.citations if c.fact_id is not None)
    tokens = (p.fact.fact_id for row in rows for p in row.parts if p.fact is not None)
    own = [i for i in dict.fromkeys((*tokens, *cited)) if i.split(".", 1)[0] in OWN_NAMESPACES]
    return tuple(resolve_fact(registry, identifier) for identifier in sorted(own))


def _view(output: FinanceAnalystOutput, inputs: ReportInputs) -> FinanceAnalystView:
    registry = inputs.computed.registry
    explanations = tuple(
        _row(TOPIC_LABELS[e.topic], e.statement, e.anchors, registry) for e in output.explanations
    )
    numbered = run_signals_of(inputs).finance_signals
    signals = tuple(
        _row(
            f"{p.signal_id} (category {int(p.category)}, {p.level.value})",
            s.reason,
            p.anchors,
            registry,
        )
        for p, s in zip(numbered, output.signals, strict=True)
    )
    injections = tuple(
        StatementRow(
            label=_citation(injection.source).label,
            basis=None,
            parts=_parts(injection.reason, registry),
            citations=(),
            anchors=(),
        )
        for injection in output.suspected_injections
    )
    return FinanceAnalystView(
        explanations=explanations,
        signals=signals,
        suspected_injections=injections,
        sources=_own_sources(registry, (*explanations, *signals, *injections)),
    )


def _build(inputs: ReportInputs) -> SectionData:
    data: dict[str, object] = {
        "empty_text": None,
        "note": None,
        "analyst": None,
        "withheld_injections": (),
        "withheld_injections_title": WITHHELD_INJECTIONS_TITLE,
    }
    part = None
    if inputs.agents is not None:
        part = next((p for p in inputs.agents.parts if p.part == FINANCE_PART), None)
    if part is None:
        data["empty_text"] = NOT_RUN_TEXT
    elif part.status is not AgentPartStatus.COMPLETED:
        data["note"] = f"{NOTE_PREFIX}{part.status_text}."
    elif not isinstance(part.output, FinanceAnalystOutput):
        data["note"] = f"{NOTE_PREFIX}{NO_OUTPUT_STATUS}."
    elif part.failed_checks:
        checks = ", ".join(check.check for check in part.failed_checks)
        data["note"] = f"{WITHHELD_PREFIX}{checks}{WITHHELD_SUFFIX}"
        # Code-written source labels only; the model's reasons stay withheld.
        data["withheld_injections"] = tuple(
            _citation(injection.source).label for injection in part.output.suspected_injections
        )
    else:
        data["analyst"] = _view(part.output, inputs)
    return data


SECTION: Final = SectionSpec(
    key=KEY, title="Finance Analyst", order=ORDER, datasets=INPUT_DATASETS, build=_build
)
"""The Finance Analyst section, discovered by its module name."""
