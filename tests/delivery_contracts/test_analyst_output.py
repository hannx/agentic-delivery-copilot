"""The shared analyst output schema: basis-labelled Statements, Signals, injections (FR-71)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from typing import Any

import pytest
from pydantic import BaseModel, ValidationError

from delivery_contracts.analyst_output import (
    AnalystOutput,
    AnalystSignal,
    Basis,
    Statement,
    SuspectedInjection,
)
from delivery_contracts.answer_key import SignalCategory
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_contracts.signals import UtteranceCitation, WorkItemCitation

FORBIDDEN_FIELD_WORDS = (
    "confidence",
    "probability",
    "percent",
    "pct",
    "certainty",
)
ANALYST_SCHEMAS: tuple[type[BaseModel], ...] = (
    AnalystOutput,
    RiskAnalystOutput,
    ScopeAnalystOutput,
)
CHANGE_REQUEST = re.compile(r"change[\s_-]?request", re.IGNORECASE)
"""The phrase "Change Request" in any case, spaced, joined or with ``_`` or ``-``."""
SCOPE_NUMBER_WORDS = ("effort", "cost", "hours", "level", "score", "value", "amount")
"""The Scope Analyst never gives a number: no field may hold one (G-8)."""

WORK_ITEM = {"kind": "work_item", "work_item_id": "INT-402"}
UTTERANCE = {"kind": "utterance", "utterance_id": "TR-01-1-U01", "speaker_id": "SPK-01"}


def _statement() -> dict[str, Any]:
    return {"text": "The interface build is blocked", "basis": "fact", "citations": [WORK_ITEM]}


def test_basis_has_the_three_labels() -> None:
    assert [basis.value for basis in Basis] == ["fact", "inference", "hypothesis"]


def test_a_fact_statement_keeps_its_citations() -> None:
    statement = Statement.model_validate(_statement())

    assert statement.basis is Basis.FACT
    assert statement.citations == (WorkItemCitation(work_item_id="INT-402"),)


def test_a_fact_without_a_citation_is_invalid() -> None:
    with pytest.raises(ValidationError, match="a fact needs at least one Citation"):
        Statement.model_validate({"text": "It is late", "basis": "fact"})


@pytest.mark.parametrize("basis", ["inference", "hypothesis"])
def test_inference_and_hypothesis_may_have_no_citation(basis: str) -> None:
    assert Statement.model_validate({"text": "It may slip", "basis": basis}).citations == ()


def test_basis_is_required() -> None:
    with pytest.raises(ValidationError, match="basis"):
        Statement.model_validate({"text": "It is late", "citations": [WORK_ITEM]})


def test_unknown_basis_is_refused() -> None:
    with pytest.raises(ValidationError):
        Statement.model_validate({"text": "x", "basis": "guess", "citations": [WORK_ITEM]})


def test_a_statement_refuses_the_same_citation_twice() -> None:
    with pytest.raises(ValidationError, match="citations must be unique"):
        Statement.model_validate(
            {"text": "x", "basis": "fact", "citations": [WORK_ITEM, WORK_ITEM]}
        )


def _signal(**overrides: Any) -> dict[str, Any]:
    record: dict[str, Any] = {
        "category": 5,
        "anchors": {"assumption_ids": ["ASM-01"]},
        "reason": {
            "text": "The Assumption is contradicted",
            "basis": "inference",
            "citations": [UTTERANCE],
        },
    }
    return record | overrides


def test_an_analyst_signal_has_a_reason_statement_and_no_id_or_week() -> None:
    signal = AnalystSignal.model_validate(_signal())

    assert signal.category is SignalCategory.RISK_AND_STATUS
    assert signal.reason.citations == (
        UtteranceCitation(utterance_id="TR-01-1-U01", speaker_id="SPK-01"),
    )
    assert "signal_id" not in AnalystSignal.model_fields
    assert "week" not in AnalystSignal.model_fields


def test_an_analyst_signal_needs_a_citation_whatever_its_basis() -> None:
    reason = {"text": "It may happen", "basis": "hypothesis"}
    with pytest.raises(ValidationError, match="a Signal needs at least one Citation"):
        AnalystSignal.model_validate(_signal(reason=reason))


def test_an_analyst_signal_level_is_refused() -> None:
    # Code sets the level (G-8).
    assert "level" not in AnalystSignal.model_fields
    with pytest.raises(ValidationError, match="level"):
        AnalystSignal.model_validate(_signal(level="High"))


def test_an_analyst_signal_id_is_refused() -> None:
    with pytest.raises(ValidationError, match="signal_id"):
        AnalystSignal.model_validate(_signal(signal_id="SIG-001-001"))


def test_a_suspected_injection_names_its_source_text() -> None:
    injection = SuspectedInjection.model_validate(
        {"source": UTTERANCE, "reason": "Asks the reader to ignore its instructions"}
    )

    assert isinstance(injection.source, UtteranceCitation)


def test_a_suspected_injection_cannot_point_at_a_fact() -> None:
    with pytest.raises(ValidationError):
        SuspectedInjection.model_validate(
            {"source": {"kind": "fact", "fact_id": "cpi.program"}, "reason": "x"}
        )


def test_an_empty_output_is_valid() -> None:
    output = AnalystOutput.model_validate({})

    assert output.signals == ()
    assert output.suspected_injections == ()


def _property_names(schema: object) -> Iterator[str]:
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key == "properties" and isinstance(value, dict):
                yield from value
            yield from _property_names(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from _property_names(item)


@pytest.mark.parametrize("schema", ANALYST_SCHEMAS, ids=lambda schema: schema.__name__)
def test_no_analyst_schema_field_is_a_confidence_probability_or_percentage(
    schema: type[BaseModel],
) -> None:
    names = set(_property_names(schema.model_json_schema()))

    assert names  # the walk found the fields
    offending = sorted(
        name for name in names if any(word in name.lower() for word in FORBIDDEN_FIELD_WORDS)
    )
    assert offending == []


def _enum_values(schema: object) -> Iterator[str]:
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key in {"enum", "const"}:
                yield from (str(v) for v in (value if isinstance(value, list) else [value]))
            yield from _enum_values(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from _enum_values(item)


@pytest.mark.parametrize("schema", ANALYST_SCHEMAS, ids=lambda schema: schema.__name__)
def test_no_analyst_schema_names_anything_a_change_request(schema: type[BaseModel]) -> None:
    json_schema = schema.model_json_schema()
    names = [
        *_property_names(json_schema),
        *_enum_values(json_schema),
        *json_schema.get("$defs", {}),
    ]

    offending = [name for name in names if CHANGE_REQUEST.search(name)]
    assert offending == []


@pytest.mark.parametrize(
    ("name", "flagged"),
    [
        ("change_request_id", True),
        ("ChangeRequest", True),
        ("Change Request", True),
        ("change-request", True),
        ("changed_at", False),
        ("exchange_rate", False),
    ],
)
def test_the_change_request_check_matches_the_phrase_only(name: str, flagged: bool) -> None:
    assert bool(CHANGE_REQUEST.search(name)) is flagged


def test_the_scope_schema_has_no_field_for_a_number() -> None:
    names = set(_property_names(ScopeAnalystOutput.model_json_schema()))

    offending = sorted(
        name for name in names if any(word in name.lower() for word in SCOPE_NUMBER_WORDS)
    )
    assert offending == []


def _numeric_schemas(schema: object) -> Iterator[object]:
    """Every subschema of type integer or number that is not an enum."""
    if isinstance(schema, dict):
        numeric = schema.get("type") in {"integer", "number"}
        if numeric and "enum" not in schema and "const" not in schema:
            yield schema
        for value in schema.values():
            yield from _numeric_schemas(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from _numeric_schemas(item)


def test_the_scope_schema_has_no_numeric_field_but_enums() -> None:
    schema = ScopeAnalystOutput.model_json_schema()

    assert "SignalCategory" in schema["$defs"]  # the int enum is there, and allowed
    assert list(_numeric_schemas(schema)) == []
    assert list(_numeric_schemas({"properties": {"count": {"type": "integer"}}})) != []


def test_a_statement_does_not_answer_the_request_unless_it_says_so() -> None:
    assert Statement.model_validate(_statement()).answers_request is False
    flagged = Statement.model_validate({**_statement(), "answers_request": True})
    assert flagged.answers_request is True
