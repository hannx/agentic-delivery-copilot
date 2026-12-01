"""The analyst number checks: no literal number, every fact ID known (G-8, AD-5, AD-7)."""

from __future__ import annotations

from collections.abc import Callable
from decimal import Decimal

import pytest

from delivery_contracts.analyst_output import (
    AnalystOutput,
    AnalystSignal,
    Basis,
    Statement,
    SuspectedInjection,
)
from delivery_contracts.answer_key import RiskLevel, SignalAnchors, SignalCategory
from delivery_contracts.boundary import validate_records
from delivery_contracts.error_log import ErrorType
from delivery_contracts.facts import Fact, FactRegistry, FactUnit, SourceReference
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.signals import FactCitation, Signal, WorkItemCitation
from delivery_contracts.transcripts import Transcript
from delivery_contracts.work_items import WorkItem
from delivery_copilot.domain.checks import CheckResult
from delivery_copilot.domain.number_checks import (
    FACT_TOKEN,
    FactRef,
    ProseText,
    analyst_prose,
    fact_ids_known,
    no_literal_numbers,
    quoted_spans,
    record_ids,
    split_fact_tokens,
    without_quotes,
)
from delivery_copilot.domain.runs import WeekSnapshot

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


KNOWN = frozenset({"INT-830", "TR-04-1-U08", "SIG-005-002", "MS-03"})


def _prose(text: str, *fact_ids: str) -> tuple[ProseText, ...]:
    return (ProseText("explanations[0].statement", text, fact_ids),)


def _numbers(texts: tuple[ProseText, ...], **flags: bool) -> CheckResult:
    return no_literal_numbers(texts, known_ids=KNOWN, **flags)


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
    result = _numbers(_prose(text))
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
        "costs rose by EUR-1200",
        "a slip into Q3-2026",
        "INT-831 is shaped like a record ID but not one of the run",
        "[[fact:margin_vs_plan.program]] or 0.5",
    ],
)
def test_a_literal_number_fails_naming_its_location(text: str) -> None:
    result = _numbers(_prose(text))
    assert not result.passed
    assert result.error_type is ErrorType.NUMBER_MISMATCH
    assert "explanations[0].statement" in result.detail


@pytest.mark.parametrize(
    ("text", "flag"),
    [
        ('burn hit "112%"', "allow_quotes"),
        (
            "burn hit \N{LEFT DOUBLE QUOTATION MARK}112%\N{RIGHT DOUBLE QUOTATION MARK}",
            "allow_quotes",
        ),
        ("likelihood L4", "allow_anchor_ids"),
    ],
)
def test_quotes_and_anchor_ids_fail_when_the_caller_does_not_allow_them(
    text: str, flag: str
) -> None:
    assert _numbers(_prose(text)).passed
    assert not _numbers(_prose(text), **{flag: False}).passed


def test_record_ids_are_every_id_of_the_week_and_the_signal_ids(
    work_item: Callable[..., WorkItem],
) -> None:
    transcript = Transcript.model_validate(
        {
            "transcript_id": "TR-01-1",
            "week": 1,
            "held_at": "2026-03-02T10:00:00+00:00",
            "participants": [{"speaker_id": "SPK-01", "role": "Architect"}],
            "utterances": [{"utterance_id": "TR-01-1-U01", "speaker_id": "SPK-01", "text": "Hi"}],
        }
    )
    snapshot = WeekSnapshot(
        program_id="PRG-HC",
        week=1,
        datasets={
            "work_items": validate_records(
                WorkItem, [work_item("A-1").model_dump(mode="json")], source="work_items"
            ),
            "transcripts": validate_records(
                Transcript, [transcript.model_dump(mode="json")], source="transcripts"
            ),
        },
        gaps=(),
    )
    signal = Signal(
        signal_id="SIG-001-001",
        category=SignalCategory.DATA_QUALITY,
        anchors=SignalAnchors(work_item_ids=("A-1",)),
        citations=(WorkItemCitation(work_item_id="A-1"),),
        week=1,
        level=RiskLevel.LOW,
        description="d",
    )
    ids = record_ids(snapshot, (signal,))
    assert {"A-1", "WS-A", "P-001", "TR-01-1", "TR-01-1-U01", "SPK-01", "SIG-001-001"} <= ids
    assert no_literal_numbers(_prose("See TR-01-1-U01 and SIG-001-001"), known_ids=ids).passed


def test_the_detail_names_every_failing_location_never_the_text() -> None:
    texts = (
        ProseText("explanations[0].statement", "burn is 112%"),
        ProseText("explanations[1].statement", "fine"),
        ProseText("signals[0].reason", "40 hours"),
    )
    result = _numbers(texts)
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
        ProseText("a", "[[fact:cpi.x]] [[fact:cpi.x]]", ("cpi.x",)),
        ProseText("b", "[[fact:Bad]]"),
    )
    result = fact_ids_known(texts, FactRegistry())
    assert result.detail == (
        "fact IDs not in the run's Fact Registry: cpi.x (in a); malformed fact tokens in: b"
    )


def test_an_unknown_id_of_no_fact_namespace_is_counted_never_echoed() -> None:
    texts = (
        ProseText("a", "[[fact:jane.doe]]"),
        ProseText("b", "[[fact:john.smith]]", ("jane.doe",)),
    )
    result = fact_ids_known(texts, FactRegistry())
    assert not result.passed
    assert result.detail == "2 fact IDs of no fact namespace in: a, b"
    assert "jane" not in result.detail
    assert "smith" not in result.detail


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


def test_quoted_spans_are_the_text_inside_straight_or_curly_double_quotes() -> None:
    text = (
        'He said "we are stuck" and \N{LEFT DOUBLE QUOTATION MARK}on Wednesday'
        '\N{RIGHT DOUBLE QUOTATION MARK}; "" is empty'
    )
    assert quoted_spans(text) == ("we are stuck", "on Wednesday", "")
    assert quoted_spans("no quote here") == ()


def test_without_quotes_removes_each_quoted_span_where_it_is() -> None:
    assert without_quotes('a "b c" b c "" d') == "a   b c   d"
