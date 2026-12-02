"""The Follow-up answer: Claims that each cite evidence, no Signals (Story 6.2, FR-71)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.analyst_output import AnalystOutput
from delivery_contracts.followup import FollowupAnswer

FACT = {"kind": "fact", "fact_id": "pareto_sku_count.program"}


def _claim(text: str = "[[fact:pareto_sku_count.program]] SKUs block most", **extra: Any) -> Any:
    return {"text": text, "basis": "fact", "citations": [FACT], **extra}


def test_an_answer_is_an_analyst_output_so_the_gate_checks_it() -> None:
    answer = FollowupAnswer.model_validate({"claims": [_claim()]})
    assert isinstance(answer, AnalystOutput)
    assert answer.claims[0].citations[0].fact_id == "pareto_sku_count.program"  # type: ignore[union-attr]  # a FactCitation here


def test_an_answer_needs_at_least_one_claim() -> None:
    with pytest.raises(ValidationError, match="claims"):
        FollowupAnswer.model_validate({"claims": []})


@pytest.mark.parametrize("basis", ["inference", "hypothesis"])
def test_every_claim_needs_a_citation_whatever_its_basis(basis: str) -> None:
    with pytest.raises(ValidationError, match="Citation"):
        FollowupAnswer.model_validate(
            {"claims": [{"text": "Most SKUs block", "basis": basis, "citations": []}]}
        )


def test_an_answer_raises_no_signals() -> None:
    signal = {
        "category": 7,
        "anchors": {"work_item_ids": ["INT-1"]},
        "reason": _claim(),
    }
    with pytest.raises(ValidationError, match="signals"):
        FollowupAnswer.model_validate({"claims": [_claim()], "signals": [signal]})


def test_an_answer_may_report_suspected_injections() -> None:
    answer = FollowupAnswer.model_validate(
        {
            "claims": [_claim()],
            "suspected_injections": [
                {
                    "source": {"kind": "work_item", "work_item_id": "INT-1"},
                    "reason": "It asks to hide risks",
                }
            ],
        }
    )
    assert len(answer.suspected_injections) == 1
