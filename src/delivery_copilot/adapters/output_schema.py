"""The structured-output schema the Claude Code CLI accepts: strict, standard JSON Schema.

The CLI checks ``--json-schema`` in strict mode and refuses any keyword that JSON Schema does
not define. Pydantic adds one: the OpenAPI ``discriminator`` of a tagged union (the Citation
union, told apart by ``kind``). :func:`strict_output_schema` drops every keyword outside JSON
Schema 2020-12 at schema positions, while property names stay as they are. The union keeps its
``oneOf`` and each member keeps its ``kind`` const, so the model can still pick the right
Citation type; Pydantic validates the returned JSON against the full model on our side, so
nothing is loosened.
"""

from __future__ import annotations

from typing import Any, Final

from pydantic import BaseModel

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
"""Every keyword of JSON Schema 2020-12; anything else is dropped."""

_SCHEMA_MAPS: Final = frozenset({"properties", "$defs", "patternProperties", "dependentSchemas"})
"""Keywords whose value maps names (not keywords) to schemas."""
_SCHEMA_LISTS: Final = frozenset({"allOf", "anyOf", "oneOf", "prefixItems"})
_SCHEMA_VALUES: Final = frozenset(
    {"items", "not", "if", "then", "else", "contains", "propertyNames", "additionalProperties"}
)


# Any: a JSON Schema is arbitrary JSON.
def _strict(schema: Any) -> Any:
    """``schema`` with every non-standard keyword dropped, recursively."""
    if not isinstance(schema, dict):
        return schema
    cleaned: dict[str, Any] = {}
    for keyword, value in schema.items():
        if keyword not in STANDARD_KEYWORDS:
            continue
        if keyword in _SCHEMA_MAPS:
            cleaned[keyword] = {name: _strict(sub) for name, sub in value.items()}
        elif keyword in _SCHEMA_LISTS:
            cleaned[keyword] = [_strict(sub) for sub in value]
        elif keyword in _SCHEMA_VALUES:
            cleaned[keyword] = _strict(value)
        else:
            cleaned[keyword] = value
    return cleaned


# Any: a JSON Schema is arbitrary JSON.
def strict_output_schema(model: type[BaseModel]) -> dict[str, Any]:
    """Return ``model``'s JSON Schema with only standard JSON Schema keywords."""
    cleaned: dict[str, Any] = _strict(model.model_json_schema())
    return cleaned
