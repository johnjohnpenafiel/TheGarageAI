"""Strict tool definitions for Claude tool calls.

With `strict: true` on a tool, the API guarantees the tool call's input
matches the schema — every required field present, enums respected. Without
it, the schema is only a strong hint: on 2026-12-07 Claude left
`meta_description` out of a `submit_post` call and the scheduled Brief died.

Strict mode accepts a subset of JSON Schema. Pydantic emits keywords outside
that subset (string lengths, regex patterns, max array sizes, defaults), so
`to_strict_schema` drops them from the copy sent to the API. Nothing is lost:
the response is still validated against the full Pydantic model in code,
which enforces every dropped rule — and the writer retries if it fails.
"""
from copy import deepcopy
from typing import Any

# Keywords strict mode rejects (or that carry no meaning for generation).
# minItems is handled separately: only 0 or 1 is accepted.
_DROPPED_KEYWORDS = frozenset(
    {
        "minLength",
        "maxLength",
        "pattern",
        "maxItems",
        "uniqueItems",
        "minimum",
        "maximum",
        "exclusiveMinimum",
        "exclusiveMaximum",
        "multipleOf",
        "default",
    }
)


def to_strict_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Return a strict-mode-compatible copy of a Pydantic JSON schema.

    Every object gets `additionalProperties: false` (strict mode requires it),
    unsupported keywords are removed, and `minItems` above 1 is dropped.
    The input is not modified.
    """
    return _strip(deepcopy(schema))


def _strip(node: Any) -> Any:
    if isinstance(node, list):
        return [_strip(item) for item in node]
    if not isinstance(node, dict):
        return node

    cleaned: dict[str, Any] = {}
    for key, value in node.items():
        if key in _DROPPED_KEYWORDS:
            continue
        if key == "minItems" and value not in (0, 1):
            continue
        if key in ("properties", "$defs"):
            # Maps of name -> subschema: recurse into each subschema, but never
            # treat a property *name* (e.g. one called "pattern") as a keyword.
            cleaned[key] = {name: _strip(sub) for name, sub in value.items()}
        else:
            cleaned[key] = _strip(value)

    if cleaned.get("type") == "object":
        cleaned["additionalProperties"] = False
    return cleaned


def strict_tool(name: str, description: str, input_schema: dict[str, Any]) -> dict[str, Any]:
    """Build a tool definition with strict mode on."""
    return {
        "name": name,
        "description": description,
        "input_schema": to_strict_schema(input_schema),
        "strict": True,
    }
