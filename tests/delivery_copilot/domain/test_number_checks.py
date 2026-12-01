"""The analyst number checks: no literal number, every fact ID known (G-8, AD-5, AD-7)."""

from __future__ import annotations

from decimal import Decimal

import pytest

from delivery_contracts.analyst_output import (
    AnalystOutput,
    AnalystSignal,
    Basis,
    Statement,
    SuspectedInjection,
)
from delivery_contracts.answer_key import SignalAnchors, SignalCategory
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.signals import FactCitation, WorkItemCitation
from delivery_copilot.domain.number_checks import (
    FACT_TOKEN,
    FactRef,
    ProseText,
    analyst_prose,
    fact_ids_known,
    no_literal_numbers,
    split_fact_tokens,
)

MARGIN = "margin_vs_plan.program"


def _registry(*identifiers: str) -> FactRegistry:
    registry = FactRegistry()
    for identifier in identifiers:
        registry.add(
            Fact.model_validate(
                {
                    "fact_id": identifier,
                    "value": Decimal("0.1"),
                    "unit": FactUnit.PERCENT,
                    "sources": (SourceReference(dataset="contract"),),
                }
            )
        )
    return registry


def _prose(text: str, *fact_ids: str) -> tuple[ProseText, ...]:
    return (ProseText("explanations[0].statement", text, fact_ids),)


# --- no_literal_numbers ---


@pytest.mark.parametrize(
    "text",
    [
        f"Margin fell to [[fact:{MARGIN}]] on INT-830",
        'The PM said "we need 3 more weeks"',
        "The PM said \N{LEFT DOUBLE QUOTATION MARK}2 people left\N{RIGHT DOUBLE QUOTATION MARK}",
        "likelihood L4 and impact I5",
        "See TR-04-1-U08, SIG-005-002 and MS-03",
        "Burn rose: hours were logged on the wrong Work Item",
    ],
)
def test_text_without_a_literal_number_passes(text: str) -> None:
    result = no_literal_numbers(_prose(text))
    assert result.passed
    assert result.check == "no_literal_numbers"


@pytest.mark.parametrize(
    "text",
    [
        "burn is 112%",
        "about 40 hours",
        "costs rose by EUR 1,200",
        "week8 was bad",
        "L6 applies",
        "int-830 is lowercase",
        "[[fact:margin_vs_plan.program]] or 0.5",
    ],
)
def test_a_literal_number_fails_naming_its_location(text: str) -> None:
    result = no_literal_numbers(_prose(text))
    assert not result.passed
    assert result.error_type is ErrorType.NUMBER_MISMATCH
    assert "explanations[0].statement" in result.detail


def test_the_detail_names_every_failing_location_never_the_text() -> None:
    texts = (
        ProseText("explanations[0].statement", "burn is 112%"),
        ProseText("explanations[1].statement", "fine"),
        ProseText("signals[0].reason", "40 hours"),
    )
    result = no_literal_numbers(texts)
    assert result.detail == (
        "literal numbers written by the agent in: explanations[0].statement, signals[0].reason"
    )
    assert "112" not in result.detail
    assert "40" not in result.detail


# --- fact_ids_known ---


def test_known_tokens_and_citations_pass() -> None:
    registry = _registry(MARGIN)
    result = fact_ids_known(_prose(f"Margin is [[fact:{MARGIN}]]", MARGIN), registry)
    assert result.passed
    assert result.check == "fact_ids_known"


def test_an_unknown_token_fails_naming_the_id_and_location() -> None:
    result = fact_ids_known(_prose("See [[fact:margin_vs_plan.ws_x]]"), _registry(MARGIN))
    assert not result.passed
    assert result.error_type is ErrorType.WRONG_CITATION
    assert result.detail == (
        "fact IDs not in the run's Fact Registry: margin_vs_plan.ws_x"
        " (in explanations[0].statement)"
    )


def test_an_unknown_fact_citation_fails() -> None:
    result = fact_ids_known(_prose("Margin fell", "cpi.program"), _registry(MARGIN))
    assert not result.passed
    assert "cpi.program" in result.detail


def test_a_malformed_token_fails_without_echoing_it() -> None:
    result = fact_ids_known(_prose("See [[fact:Margin]] and [[fact:]]"), _registry(MARGIN))
    assert not result.passed
    assert result.error_type is ErrorType.WRONG_CITATION
    assert result.detail == "malformed fact tokens in: explanations[0].statement"
    assert "Margin" not in result.detail


def test_unknown_and_malformed_are_named_together_once_each() -> None:
    texts = (
        ProseText("a", "[[fact:x.y]] [[fact:x.y]]", ("x.y",)),
        ProseText("b", "[[fact:Bad]]"),
    )
    result = fact_ids_known(texts, FactRegistry())
    assert result.detail == (
        "fact IDs not in the run's Fact Registry: x.y (in a); malformed fact tokens in: b"
    )


# --- analyst_prose ---


def _statement(text: str, *citations: FactCitation | WorkItemCitation) -> Statement:
    basis = Basis.FACT if citations else Basis.INFERENCE
    return Statement(text=text, basis=basis, citations=citations)


def test_analyst_prose_collects_every_statement_and_injection_reason() -> None:
    output = AnalystOutput(
        signals=(
            AnalystSignal(
                category=SignalCategory.DATA_QUALITY,
                anchors=SignalAnchors(work_item_ids=("FIN-1",)),
                reason=_statement(
                    "Hours on FIN-1",
                    WorkItemCitation(work_item_id="FIN-1"),
                    FactCitation(fact_id=MARGIN),
                ),
            ),
        ),
        suspected_injections=(
            SuspectedInjection(
                source=WorkItemCitation(work_item_id="FIN-2"), reason="It asks to hide risks"
            ),
        ),
    )
    assert analyst_prose(output) == (
        ProseText("signals[0].reason", "Hours on FIN-1", (MARGIN,)),
        ProseText("suspected_injections[0].reason", "It asks to hide risks"),
    )


def test_analyst_prose_walks_nested_statements_of_a_subclass() -> None:
    output = RiskAnalystOutput.model_validate(
        {
            "raid_entries": [
                {
                    "raid_type": "Risk",
                    "description": {"text": "d", "basis": "hypothesis"},
                    "anchors": {"work_item_ids": ["W-1"]},
                    "likelihood": {
                        "low": 2,
                        "anchors": ["L2"],
                        "reason": {
                            "text": "l",
                            "basis": "fact",
                            "citations": [{"kind": "work_item", "work_item_id": "W-1"}],
                        },
                    },
                    "impact": {
                        "low": 2,
                        "anchors": ["I2"],
                        "reason": {"text": "i", "basis": "inference"},
                    },
                }
            ]
        }
    )
    locations = [text.location for text in analyst_prose(output)]
    assert locations == [
        "raid_entries[0].description",
        "raid_entries[0].likelihood.reason",
        "raid_entries[0].impact.reason",
    ]


# --- split_fact_tokens ---


def test_split_fact_tokens_gives_text_and_fact_parts_in_order() -> None:
    assert split_fact_tokens(f"Margin [[fact:{MARGIN}]] fell; burn [[fact:cpi.program]]") == (
        "Margin ",
        FactRef(MARGIN),
        " fell; burn ",
        FactRef("cpi.program"),
    )
    assert split_fact_tokens("plain") == ("plain",)
    assert FACT_TOKEN.findall(f"[[fact:{MARGIN}]]") == [MARGIN]
