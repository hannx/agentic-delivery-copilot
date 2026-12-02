"""The Follow-up case (UJ-1, catalogue eval 11): the answer's SKU set against the answer key.

The eval asks the answer key's Follow-up question once, on repeat 1's last run. Code reads
every ``SKU-<digits>`` the gated answer's Claims name and compares that set with the key's
``follow_up.pareto_sku_ids`` (order ignored): the same set passes, any other fails. Apart
from the set, it reports whether every Claim was cited: the answer has Claims, each has a
Citation and the verification gate left none unverified. No model judges the set (G-8);
plain set arithmetic, no I/O.
"""

from __future__ import annotations

import re
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum
from typing import Final

from delivery_contracts.answer_key import FollowUpAnswer
from delivery_contracts.base import ContractModel
from delivery_contracts.followup import FollowupAnswer
from delivery_copilot.domain.followup import FollowupRecord
from evals.risk_scoring import NOT_ASSESSED_TEXT

SKU_PATTERN: Final = re.compile(r"(?<![\w-])SKU-\d+(?![\w-])")
"""A whole ``SKU-<digits>`` token, not part of a longer one (``XSKU-1``, ``SKU-1-B``)."""
CASE_TITLE: Final = "Follow-up case (UJ-1)"
NO_TRACE_TEXT: Final = "no trace"
CENT: Final = Decimal("0.01")
CLAIMS_PREFIX: Final = "claims["


class FollowupOutcome(StrEnum):
    """How the eval did on the Follow-up case."""

    PASS = "pass"  # noqa: S105  # an outcome, not a password
    FAIL = "fail"
    NOT_ASSESSED = NOT_ASSESSED_TEXT
    NOT_RUN = "not run"


class FollowupCase(ContractModel):
    """The Follow-up case of one eval: the question, the SKU sets and the Claims' Citations."""

    question: str
    expected_sku_ids: tuple[str, ...]
    outcome: FollowupOutcome
    reason: str | None = None
    """Why it was not run, or the status text of a call that gave no answer."""
    error: str | None = None
    """The text of the error asking the Follow-up raised."""
    answered: bool = False
    run_id: str | None = None
    followup_id: str | None = None
    found_sku_ids: tuple[str, ...] = ()
    matched_count: int = 0
    missing_sku_ids: tuple[str, ...] = ()
    extra_sku_ids: tuple[str, ...] = ()
    claims: int = 0
    cited_claims: int = 0
    """Claims with at least one Citation that the gate did not leave unverified."""
    every_claim_cited: bool | None = None
    """None when no Follow-up was asked."""
    cost_usd: Decimal | None = None
    """The Follow-up's agent cost; None when unknown or when none was asked."""
    trace_link: str | None = None
    """The Follow-up's trace URL; None without a trace backend."""


def followup_cost(record: FollowupRecord) -> Decimal | None:
    """The Follow-up's agent cost: 0 without calls, None when a call reported no cost."""
    budget = record.agent_budget
    if budget is None or budget.calls == 0:
        return Decimal(0)
    return budget.cost_usd


def _named_skus(answer: FollowupAnswer) -> set[str]:
    return {sku for claim in answer.claims for sku in SKU_PATTERN.findall(claim.text)}


def _cited_claims(record: FollowupRecord, answer: FollowupAnswer) -> int:
    unverified = {claim.location for claim in record.unverified}
    return sum(
        bool(claim.citations) and f"{CLAIMS_PREFIX}{index}]" not in unverified
        for index, claim in enumerate(answer.claims)
    )


def score_followup(
    record: FollowupRecord,
    expected: FollowUpAnswer,
    trace_link: str | None,
    cost: Decimal | None,
) -> FollowupCase:
    """Score an asked Follow-up: pass when its answer names exactly the key's SKU set."""
    base = FollowupCase(
        question=expected.question,
        expected_sku_ids=expected.pareto_sku_ids,
        outcome=FollowupOutcome.FAIL,
        run_id=record.run_id,
        followup_id=record.followup_id,
        cost_usd=cost,
        trace_link=trace_link,
        every_claim_cited=False,
    )
    answer = record.answer
    if not record.answered or answer is None:
        return base.model_copy(update={"reason": record.status_text})
    found = _named_skus(answer)
    key = set(expected.pareto_sku_ids)
    claims = len(answer.claims)
    cited = _cited_claims(record, answer)
    return base.model_copy(
        update={
            "outcome": FollowupOutcome.PASS if found == key else FollowupOutcome.FAIL,
            "answered": True,
            "found_sku_ids": tuple(sorted(found)),
            "matched_count": len(found & key),
            "missing_sku_ids": tuple(sku for sku in expected.pareto_sku_ids if sku not in found),
            "extra_sku_ids": tuple(sorted(found - key)),
            "claims": claims,
            "cited_claims": cited,
            "every_claim_cited": claims > 0 and cited == claims,
        }
    )


def followup_not_assessed(expected: FollowUpAnswer) -> FollowupCase:
    """The case of a code-only eval: no Follow-up is asked."""
    return FollowupCase(
        question=expected.question,
        expected_sku_ids=expected.pareto_sku_ids,
        outcome=FollowupOutcome.NOT_ASSESSED,
    )


def followup_not_run(expected: FollowUpAnswer, reason: str) -> FollowupCase:
    """The case when the Follow-up could not be asked, and why."""
    return FollowupCase(
        question=expected.question,
        expected_sku_ids=expected.pareto_sku_ids,
        outcome=FollowupOutcome.NOT_RUN,
        reason=reason,
    )


def followup_failed(expected: FollowUpAnswer, run_id: str, error: str) -> FollowupCase:
    """The case when asking the Follow-up raised: a fail with the error's text."""
    return FollowupCase(
        question=expected.question,
        expected_sku_ids=expected.pareto_sku_ids,
        outcome=FollowupOutcome.FAIL,
        error=error,
        run_id=run_id,
        every_claim_cited=False,
    )


def followup_cost_unknown(case: FollowupCase | None) -> bool:
    """Whether a Follow-up was asked and its agent cost was not reported."""
    return case is not None and case.followup_id is not None and case.cost_usd is None


def _money(amount: Decimal | None) -> str:
    if amount is None:
        return "unknown"
    return f"${amount.quantize(CENT, rounding=ROUND_HALF_UP)}"


def _result_line(case: FollowupCase) -> str:
    if not case.answered:
        what = f"error: {case.error}" if case.error is not None else f"no answer: {case.reason}"
        return f"  Run {case.run_id}; {what}; every Claim cited: no"
    cited = "yes" if case.every_claim_cited else "no"
    return (
        f"  Run {case.run_id}; SKUs {case.matched_count} of {len(case.expected_sku_ids)} match "
        f"the answer key; every Claim cited: {cited} ({case.cited_claims} of {case.claims})"
    )


def followup_lines(case: FollowupCase) -> list[str]:
    """The console lines of the Follow-up case."""
    head = f"{CASE_TITLE}: {case.outcome.value}"
    if case.outcome is FollowupOutcome.NOT_RUN:
        head += f": {case.reason}"
    lines = [head, f"  Question: {case.question}"]
    if case.outcome in (FollowupOutcome.NOT_RUN, FollowupOutcome.NOT_ASSESSED):
        return lines
    lines.append(_result_line(case))
    if case.missing_sku_ids or case.extra_sku_ids:
        missing = ", ".join(case.missing_sku_ids) or "none"
        extra = ", ".join(case.extra_sku_ids) or "none"
        lines.append(f"  Missing SKUs: {missing}; extra SKUs: {extra}")
    lines.append(f"  Cost {_money(case.cost_usd)}; trace: {case.trace_link or NO_TRACE_TEXT}")
    return lines
