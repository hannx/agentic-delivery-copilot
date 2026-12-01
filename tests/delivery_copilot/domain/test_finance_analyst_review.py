"""The Finance Analyst's claim rules and its Signals as proposals (G-8, Story 3.9)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.answer_key import RiskLevel, SignalCategory
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.signals import WorkItemCitation
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.claim_checks import ClaimRecords, check_claim
from delivery_copilot.domain.claims import analyst_claims
from delivery_copilot.domain.finance_analyst_review import (
    FINANCE_CLAIM_RULES,
    FINANCE_PART,
    finance_signal_proposals,
)

MARGIN = "margin_vs_plan.program"
KNOWN = frozenset({"FIN-1"})


def _output(text: str, fact_id: str = MARGIN) -> FinanceAnalystOutput:
    return FinanceAnalystOutput.model_validate(
        {
            "explanations": [
                {
                    "topic": "margin",
                    "statement": {
                        "text": text,
                        "basis": "fact",
                        "citations": [{"kind": "fact", "fact_id": fact_id}],
                    },
                }
            ],
            "signals": [
                {
                    "category": 7,
                    "anchors": {"work_item_ids": ["FIN-1"]},
                    "reason": {
                        "text": "A full week was booked on FIN-1, outside the staffed Workstream",
                        "basis": "fact",
                        "citations": [{"kind": "work_item", "work_item_id": "FIN-1"}],
                    },
                }
            ],
        }
    )


def _registry() -> FactRegistry:
    registry = FactRegistry()
    registry.add(
        Fact.model_validate(
            {
                "fact_id": MARGIN,
                "value": Decimal("-0.02"),
                "unit": FactUnit.PERCENT,
                "sources": (SourceReference(dataset="contract"),),
            }
        )
    )
    return registry


def _results(output: FinanceAnalystOutput) -> dict[str, CheckResult]:
    """The checks of the output's explanation under the Finance claim rules."""
    records = ClaimRecords(known_ids=KNOWN, registry=_registry())
    claims = {claim.location: claim for claim in analyst_claims(output)}
    first = claims["explanations[0].statement"]
    return {r.check: r for r in check_claim(first, records, FINANCE_CLAIM_RULES)}


def test_the_part_is_finance() -> None:
    assert FINANCE_PART == "finance"


def test_a_clean_output_passes_both_number_checks() -> None:
    results = _results(_output(f"Margin fell to [[fact:{MARGIN}]] on FIN-1"))
    assert results["no_literal_numbers"].passed
    assert results["fact_ids_known"].passed


def test_a_literal_number_and_an_unknown_fact_each_fail_their_check() -> None:
    results = _results(_output("Burn is 112% [[fact:cpi.program]]", fact_id="cpi.program"))
    literal, known = results["no_literal_numbers"], results["fact_ids_known"]
    assert literal.error_type is ErrorType.NUMBER_MISMATCH
    assert known.error_type is ErrorType.WRONG_CITATION
    assert "cpi.program" in known.detail


def test_each_signal_becomes_a_category_7_proposal_at_level_low() -> None:
    [proposal] = finance_signal_proposals(_output("ok [[fact:margin_vs_plan.program]]"), week=8)
    assert proposal.category is SignalCategory.DATA_QUALITY
    assert proposal.level is RiskLevel.LOW
    assert proposal.week == 8
    assert proposal.anchors.work_item_ids == ("FIN-1",)
    assert proposal.citations == (WorkItemCitation(work_item_id="FIN-1"),)
    assert proposal.description.startswith("A full week was booked on FIN-1")


@pytest.mark.parametrize(
    "text", ['The PM said "burn hit 112%"', "likelihood L4", "FIN-2 is not known"]
)
def test_quotes_anchor_ids_and_unknown_ids_may_not_hold_digits(text: str) -> None:
    assert _results(_output(text))["no_literal_numbers"].error_type is ErrorType.NUMBER_MISMATCH
