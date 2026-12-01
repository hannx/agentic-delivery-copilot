"""The Finance Analyst's output: explanations and category 7 Signals (FR-13 to FR-15)."""

from __future__ import annotations

from typing import Any

import pytest
from pydantic import ValidationError

from delivery_contracts.analyst_output import AnalystOutput, Basis
from delivery_contracts.finance_analyst import (
    FinanceAnalystOutput,
    FinanceExplanation,
    FinanceTopic,
)

FACT = {"kind": "fact", "fact_id": "margin_vs_plan.program"}
WORK_ITEM = {"kind": "work_item", "work_item_id": "FIN-1"}


def _explanation(**overrides: Any) -> dict[str, Any]:
    return {
        "topic": "margin",
        "statement": {
            "text": "Margin fell to [[fact:margin_vs_plan.program]]",
            "basis": "fact",
            "citations": [FACT],
        },
    } | overrides


def _signal(**overrides: Any) -> dict[str, Any]:
    return {
        "category": 7,
        "anchors": {"work_item_ids": ["FIN-1"]},
        "reason": {
            "text": "Hours on the wrong Work Item",
            "basis": "fact",
            "citations": [WORK_ITEM],
        },
    } | overrides


def test_an_explanation_has_a_topic_a_basis_and_optional_anchors() -> None:
    explanation = FinanceExplanation.model_validate(_explanation())
    assert explanation.topic is FinanceTopic.MARGIN
    assert explanation.statement.basis is Basis.FACT
    assert explanation.anchors is None  # the whole Program

    anchored = FinanceExplanation.model_validate(
        _explanation(topic="burn", anchors={"workstream_ids": ["WS-FIN"]})
    )
    assert anchored.anchors is not None
    assert anchored.anchors.workstream_ids == ("WS-FIN",)


def test_the_topics_are_margin_burn_evm_and_contingency() -> None:
    assert [topic.value for topic in FinanceTopic] == ["margin", "burn", "evm", "contingency"]


def test_an_explanation_needs_a_citation_whatever_its_basis() -> None:
    statement = {"text": "Margin may fall", "basis": "inference"}
    with pytest.raises(ValidationError, match="an explanation needs at least one Citation"):
        FinanceExplanation.model_validate(_explanation(statement=statement))


def test_the_output_extends_the_shared_analyst_output() -> None:
    output = FinanceAnalystOutput.model_validate(
        {"explanations": [_explanation()], "signals": [_signal()]}
    )
    assert isinstance(output, AnalystOutput)
    assert len(output.explanations) == 1
    assert FinanceAnalystOutput().explanations == ()


def test_every_signal_is_category_7() -> None:
    with pytest.raises(ValidationError, match="Finance Analyst Signals must be category 7"):
        FinanceAnalystOutput.model_validate({"signals": [_signal(category=3)]})


def test_every_signal_is_anchored_to_a_work_item() -> None:
    with pytest.raises(ValidationError, match="anchored to at least one Work Item"):
        FinanceAnalystOutput.model_validate(
            {"signals": [_signal(anchors={"workstream_ids": ["WS-FIN"]})]}
        )
