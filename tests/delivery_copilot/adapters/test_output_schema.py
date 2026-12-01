"""The structured-output schema sent to the Claude Code CLI is strict, standard JSON Schema.

The CLI validates ``--json-schema`` in strict mode and refuses any keyword that is not part of
JSON Schema, such as Pydantic's OpenAPI ``discriminator`` (found by the owner's first real
run: every analyst failed before its model call). These tests build each analyst's schema as
the adapter sends it and check it the strict way, with no CLI and no model.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any, Final

import pytest
from jsonschema import Draft202012Validator  # type: ignore[import-untyped]  # ships no stubs; tests only
from pydantic import BaseModel

from delivery_contracts.claim_revision import ClaimRevisionOutput
from delivery_contracts.finance_analyst import FinanceAnalystOutput
from delivery_contracts.model_roles import DEFAULT_MODEL_ROLES, AgentRole
from delivery_contracts.raid import RiskAnalystOutput
from delivery_contracts.scope import ScopeAnalystOutput
from delivery_copilot.adapters.llm_claude_sdk import ClaudeSdkLLM
from delivery_copilot.adapters.output_schema import strict_output_schema
from delivery_copilot.agents.runtime_dir import AGENT_RUNTIME_DIR
from delivery_copilot.agents.toolbox import PRODUCT_TOOLS
from delivery_copilot.ports.llm import LLMRequest

STANDARD_KEYWORDS: Final = frozenset(
    {
        # Core
        "$schema", "$id", "$ref", "$defs", "$anchor", "$dynamicRef", "$dynamicAnchor",
        "$comment", "$vocabulary",
        # Applicators
        "allOf", "anyOf", "oneOf", "not", "if", "then", "else", "dependentSchemas",
        "prefixItems", "items", "contains", "properties", "patternProperties",
        "additionalProperties", "propertyNames",
        # Validation
        "type", "enum", "const", "multipleOf", "maximum", "exclusiveMaximum", "minimum",
        "exclusiveMinimum", "maxLength", "minLength", "pattern", "maxItems", "minItems",
        "uniqueItems", "maxContains", "minContains", "maxProperties", "minProperties",
        "required", "dependentRequired", "format",
        # Meta-data
        "title", "description", "default", "deprecated", "readOnly", "writeOnly", "examples",
    }
)  # fmt: skip
"""Every keyword of JSON Schema 2020-12; anything else fails a strict validator."""

_SCHEMA_MAPS: Final = frozenset({"properties", "$defs", "patternProperties", "dependentSchemas"})
_SCHEMA_LISTS: Final = frozenset({"allOf", "anyOf", "oneOf", "prefixItems"})
_SCHEMA_VALUES: Final = frozenset(
    {"items", "not", "if", "then", "else", "contains", "propertyNames", "additionalProperties"}
)

ANALYST_SCHEMAS: Final = [
    (AgentRole.RISK_ANALYST, RiskAnalystOutput),
    (AgentRole.FINANCE_ANALYST, FinanceAnalystOutput),
    (AgentRole.SCOPE_ANALYST, ScopeAnalystOutput),
    # The verification gate's revision call (Story 3.9), in an analyst's own role.
    (AgentRole.RISK_ANALYST, ClaimRevisionOutput),
]


# Any: a JSON Schema is arbitrary JSON.
def _keywords(schema: Any) -> Iterator[str]:
    """Every keyword used at a schema position (property names are not keywords)."""
    if not isinstance(schema, dict):
        return
    for keyword, value in schema.items():
        yield keyword
        if keyword in _SCHEMA_MAPS:
            for sub in value.values():
                yield from _keywords(sub)
        elif keyword in _SCHEMA_LISTS:
            for sub in value:
                yield from _keywords(sub)
        elif keyword in _SCHEMA_VALUES:
            yield from _keywords(value)


def _sent_schema(role: AgentRole, model: type[BaseModel]) -> dict[str, Any]:
    """The schema the adapter sends; no call is made (the session guard refuses one)."""
    adapter = ClaudeSdkLLM(DEFAULT_MODEL_ROLES, AGENT_RUNTIME_DIR, tools=PRODUCT_TOOLS)
    request = LLMRequest(role=role, system_prompt="s", user_prompt="u", output_schema=model)
    output_format = adapter.build_options(request).output_format
    assert output_format is not None
    assert output_format["type"] == "json_schema"
    schema: dict[str, Any] = output_format["schema"]
    return schema


@pytest.mark.parametrize(("role", "model"), ANALYST_SCHEMAS)
def test_each_analyst_schema_sent_is_strict_standard_json_schema(
    role: AgentRole, model: type[BaseModel]
) -> None:
    schema = _sent_schema(role, model)

    unknown = sorted(set(_keywords(schema)) - STANDARD_KEYWORDS)
    assert unknown == [], f"{model.__name__} sends non-standard keywords {unknown}"
    Draft202012Validator.check_schema(schema)


def test_the_pydantic_schema_itself_holds_the_keyword_the_cli_refused() -> None:
    raw = RiskAnalystOutput.model_json_schema()

    assert "discriminator" in set(_keywords(raw))


def test_citations_keep_one_of_with_their_kind_values() -> None:
    schema = strict_output_schema(RiskAnalystOutput)

    citation_unions = [
        options
        for definition in schema["$defs"].values()
        for options in _one_ofs(definition)
        if all("$ref" in option for option in options)
    ]
    assert citation_unions, "the Citation union lost its oneOf"
    kinds = {
        schema["$defs"][option["$ref"].rsplit("/", 1)[1]]["properties"]["kind"]["const"]
        for options in citation_unions
        for option in options
    }
    assert {"work_item", "utterance", "fact"} <= kinds


# Any: a JSON Schema is arbitrary JSON.
def _one_ofs(schema: Any) -> Iterator[list[Any]]:
    if isinstance(schema, dict):
        for keyword, value in schema.items():
            if keyword == "oneOf":
                yield value
            yield from _one_ofs(value)
    elif isinstance(schema, list):
        for item in schema:
            yield from _one_ofs(item)


def test_a_valid_analyst_output_still_fits_the_strict_schema() -> None:
    output = RiskAnalystOutput.model_validate(
        {
            "signals": [
                {
                    "category": 5,
                    "anchors": {"work_item_ids": ["WI-1"]},
                    "reason": {
                        "text": "Blocked",
                        "basis": "fact",
                        "citations": [{"kind": "work_item", "work_item_id": "WI-1"}],
                    },
                }
            ]
        }
    )

    Draft202012Validator(strict_output_schema(RiskAnalystOutput)).validate(
        output.model_dump(mode="json")
    )


def test_property_names_that_look_like_keywords_are_kept() -> None:
    class Odd(BaseModel):
        discriminator: str

    schema = strict_output_schema(Odd)

    assert "discriminator" in schema["properties"]
    assert schema["required"] == ["discriminator"]


@pytest.mark.parametrize("sdk_tool", PRODUCT_TOOLS, ids=lambda sdk_tool: sdk_tool.name)
# Any: an SDK tool is generic over its handler's input.
def test_every_query_tools_input_schema_is_standard_json_schema(sdk_tool: Any) -> None:
    unknown = sorted(set(_keywords(sdk_tool.input_schema)) - STANDARD_KEYWORDS)

    assert unknown == [], f"tool {sdk_tool.name} sends non-standard keywords {unknown}"


def test_every_role_including_the_support_verifier_gets_the_strict_schema() -> None:
    for role in AgentRole:
        schema = _sent_schema(role, RiskAnalystOutput)

        assert "discriminator" not in set(_keywords(schema))
