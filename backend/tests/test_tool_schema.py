from services.tool_schema import strict_tool, to_strict_schema


def test_drops_unsupported_keywords_and_closes_objects():
    schema = {
        "type": "object",
        "properties": {
            "slug": {"type": "string", "minLength": 1, "pattern": "^[a-z]+$"},
            "tags": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 2},
            "many": {"type": "array", "items": {"type": "string"}, "minItems": 3},
            "when": {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}], "default": None},
        },
        "required": ["slug", "tags"],
    }
    out = to_strict_schema(schema)

    assert out["additionalProperties"] is False
    assert out["properties"]["slug"] == {"type": "string"}
    assert out["properties"]["tags"] == {"type": "array", "items": {"type": "string"}, "minItems": 1}
    assert "minItems" not in out["properties"]["many"]
    assert out["properties"]["when"] == {"anyOf": [{"type": "string", "format": "date"}, {"type": "null"}]}
    assert out["required"] == ["slug", "tags"]


def test_property_named_like_a_keyword_is_kept():
    schema = {"type": "object", "properties": {"pattern": {"type": "string"}, "default": {"type": "string"}}}
    out = to_strict_schema(schema)
    assert set(out["properties"]) == {"pattern", "default"}


def test_nested_defs_are_closed():
    schema = {
        "type": "object",
        "properties": {"src": {"$ref": "#/$defs/Src"}},
        "$defs": {"Src": {"type": "object", "properties": {"url": {"type": "string"}}}},
    }
    out = to_strict_schema(schema)
    assert out["$defs"]["Src"]["additionalProperties"] is False


def test_input_is_not_mutated():
    schema = {"type": "object", "properties": {"a": {"type": "string", "minLength": 1}}}
    to_strict_schema(schema)
    assert schema == {"type": "object", "properties": {"a": {"type": "string", "minLength": 1}}}


def test_strict_tool_shape():
    tool = strict_tool("t", "desc", {"type": "object", "properties": {}})
    assert tool == {
        "name": "t",
        "description": "desc",
        "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
        "strict": True,
    }
