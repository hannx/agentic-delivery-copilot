"""The Follow-up Run Report: the view of one Follow-up's page (Story 6.2, FR-10, FR-17).

A self-contained page for the DM only, in the Follow-up's own folder. It carries the
synthetic-data label, links back to the Weekly Run's page, and shows the question, each Claim
of the gated answer with every fact token replaced by its value from :func:`resolve_fact` and
linked to the fact's source list on the page, its basis and Citations, and why an unverified
Claim is unverified. With no answer it says so with the call's status. Then the fact sources,
the week's data gaps, the Follow-up's Error Log entries and its cost. Built by code only; the
renderer escapes every text.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Final

from delivery_contracts.analyst_output import Statement, SuspectedInjection
from delivery_contracts.error_log import ErrorLogEntry
from delivery_contracts.facts import FactRegistry
from delivery_contracts.signals import Citation, FactCitation
from delivery_copilot.domain.facts import ResolvedFact, fact_anchor, resolve_fact
from delivery_copilot.domain.followup import NO_ANSWER_TEXT, FollowupRecord, citation_label
from delivery_copilot.domain.number_checks import FactRef, split_fact_tokens
from delivery_copilot.domain.report_section_error_log import NO_REFS_TEXT, ErrorLogRow
from delivery_copilot.domain.report_section_finance_analyst import CitationView, ProsePart
from delivery_copilot.domain.run_report import AUDIENCE_LABEL, SYNTHETIC_LABEL
from delivery_copilot.domain.runs import AgentBudgetRecord, RunRecord

USD_QUANTUM: Final = Decimal("0.0001")
NO_GAPS_TEXT: Final = "Every source operation of the week loaded."
NO_ERRORS_TEXT: Final = "No check failed in this Follow-up."
NO_COST_TEXT: Final = "No agent call was made."
REVIEW_PAGE: Final = "../../review/run-report.html"
FINAL_PAGE: Final = "../../final/run-report.html"
"""The Weekly Run's page in review and once final, relative to the Follow-up's folder."""
MOVES_NOTE: Final = "The Weekly Run's page moves to final/ when the week is finalised."


@dataclass(frozen=True)
class FollowupClaimRow:
    """One Claim as the page shows it: resolved text, basis, Citations and verdict."""

    label: str
    basis: str | None
    parts: tuple[ProsePart, ...]
    citations: tuple[CitationView, ...]
    unverified: str | None = None


@dataclass(frozen=True)
class FollowupReport:
    """Everything the Follow-up Run Report page shows."""

    followup_id: str
    program_id: str
    week: int
    run_id: str
    run_status: str
    review_report_href: str | None
    """The Weekly Run's page in review; None when the run was final when asked."""
    final_report_href: str
    link_note: str | None
    """Says the page moves to final/ when the week is finalised; None for a final run."""
    asked_at: str
    question: str
    status_text: str
    detail: str | None
    claims: tuple[FollowupClaimRow, ...]
    suspected_injections: tuple[FollowupClaimRow, ...]
    sources: tuple[ResolvedFact, ...]
    gaps: tuple[str, ...]
    error_log: tuple[ErrorLogRow, ...]
    cost_line: str
    synthetic_label: str = SYNTHETIC_LABEL
    audience_label: str = AUDIENCE_LABEL
    no_answer_text: str = NO_ANSWER_TEXT
    no_gaps_text: str = NO_GAPS_TEXT
    no_errors_text: str = NO_ERRORS_TEXT


def _part(part: str | FactRef, registry: FactRegistry) -> ProsePart:
    if not isinstance(part, FactRef):
        return ProsePart(text=part)
    if part.fact_id not in registry:  # unverified: the gate named the unknown fact
        return ProsePart(text=f"[[fact:{part.fact_id}]]")
    return ProsePart(text=part.fact_id, fact=resolve_fact(registry, part.fact_id))


def _citation(citation: Citation, registry: FactRegistry) -> CitationView:
    label = citation_label(citation)
    if isinstance(citation, FactCitation) and citation.fact_id in registry:
        return CitationView(
            label=label, anchor=fact_anchor(citation.fact_id), fact_id=citation.fact_id
        )
    return CitationView(label=label)


def _row(
    label: str, statement: Statement, registry: FactRegistry, reason: str | None
) -> FollowupClaimRow:
    return FollowupClaimRow(
        label=label,
        basis=statement.basis.value,
        parts=tuple(_part(part, registry) for part in split_fact_tokens(statement.text)),
        citations=tuple(_citation(citation, registry) for citation in statement.citations),
        unverified=reason,
    )


def _injection_row(
    injection: SuspectedInjection, registry: FactRegistry, reason: str | None
) -> FollowupClaimRow:
    return FollowupClaimRow(
        label=citation_label(injection.source),
        basis=None,
        parts=tuple(_part(part, registry) for part in split_fact_tokens(injection.reason)),
        citations=(),
        unverified=reason,
    )


def _sources(registry: FactRegistry, rows: Sequence[FollowupClaimRow]) -> tuple[ResolvedFact, ...]:
    tokens = (part.fact.fact_id for row in rows for part in row.parts if part.fact is not None)
    cited = (c.fact_id for row in rows for c in row.citations if c.fact_id is not None)
    return tuple(resolve_fact(registry, i) for i in sorted(dict.fromkeys((*tokens, *cited))))


def _usd(amount: Decimal) -> Decimal:
    return amount.quantize(USD_QUANTUM, rounding=ROUND_HALF_UP)


def format_budget_record(budget: AgentBudgetRecord | None) -> str:
    """The Follow-up's spend cap line: cap, cost, calls and tokens (half up, 4 places)."""
    if budget is None:
        return NO_COST_TEXT
    calls = "agent call" if budget.calls == 1 else "agent calls"
    if budget.cost_usd is None:
        spent = f"cost not complete: {budget.calls_without_cost} of {budget.calls} {calls}"
        spent += " reported no cost"
    else:
        spent = f"spent USD {_usd(budget.cost_usd)} in {budget.calls} {calls}"
    return (
        f"Spend cap USD {_usd(budget.max_budget_usd)}; {spent}; tokens: "
        f"{budget.input_tokens} input, {budget.output_tokens} output, {budget.total_tokens} total"
    )


def _error_row(entry: ErrorLogEntry) -> ErrorLogRow:
    return ErrorLogRow(
        error_type=entry.error_type.value,
        found_by=entry.found_by,
        caught_by=entry.caught_by.value,
        source_refs=", ".join(entry.source_refs) or NO_REFS_TEXT,
        detail=entry.detail,
    )


def build_followup_report(
    followup: FollowupRecord,
    record: RunRecord,
    registry: FactRegistry,
    error_log: Sequence[ErrorLogEntry],
) -> FollowupReport:
    """Return the page view of ``followup`` on run ``record``.

    Args:
        followup: The Follow-up as recorded.
        record: Its Weekly Run's record (the week's data gaps come from it).
        registry: The Fact Registry after the Follow-up: the run's facts and every new one.
        error_log: The Follow-up's Error Log entries; entries of other runs are left out.
    """
    reasons = {claim.location: claim.reason for claim in followup.unverified}
    claims: tuple[FollowupClaimRow, ...] = ()
    injections: tuple[FollowupClaimRow, ...] = ()
    if followup.answer is not None:
        claims = tuple(
            _row(f"Claim {index}", claim, registry, reasons.get(f"claims[{index - 1}]"))
            for index, claim in enumerate(followup.answer.claims, start=1)
        )
        injections = tuple(
            _injection_row(
                injection, registry, reasons.get(f"suspected_injections[{index}].reason")
            )
            for index, injection in enumerate(followup.answer.suspected_injections)
        )
    return FollowupReport(
        followup_id=followup.followup_id,
        program_id=followup.program_id,
        week=followup.week,
        run_id=followup.run_id,
        run_status=followup.run_status,
        review_report_href=REVIEW_PAGE if followup.run_status == "review" else None,
        final_report_href=FINAL_PAGE,
        link_note=MOVES_NOTE if followup.run_status == "review" else None,
        asked_at=followup.asked_at.isoformat(),
        question=followup.question,
        status_text=followup.status_text,
        detail=followup.detail,
        claims=claims,
        suspected_injections=injections,
        sources=_sources(registry, (*claims, *injections)),
        gaps=tuple(
            f"{gap.operation.value}: {gap.reason.value} ({', '.join(gap.datasets)})"
            for gap in record.gaps
        ),
        error_log=tuple(
            _error_row(entry) for entry in error_log if entry.run_id == followup.followup_id
        ),
        cost_line=format_budget_record(followup.agent_budget),
    )
