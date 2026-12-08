from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from schemas.blog_writer import GeneratedPost
from services.blog_writer import (
    SUBMIT_POST_TOOL,
    TOOL_NAME,
    BlogWriterError,
    generate_post,
)
from services.news_fetcher import Article


VALID_TOOL_INPUT: dict = {
    "title": "Voice Agents Reshape the Service Drive",
    "slug": "voice-agents-reshape-service-drive",
    "summary": "Dealerships are deploying AI voice agents to triage service calls. Early adopters report higher capture rates. The trend is accelerating.",
    "meta_description": "How AI voice agents are changing dealership service operations.",
    "body": "## Intro\n\nVoice AI is now in the lane...\n\n" + ("Filler paragraph. " * 50),
    "tags": ["Voice AI", "CRM"],
    "story_type": "Field Report",
    "sources": [
        {
            "title": "Voice AI hits the dealership floor",
            "url": "https://example.com/voice-ai",
            "publisher": "example.com",
            "published_date": "2026-05-10",
        }
    ],
}


def _article() -> Article:
    return Article(
        title="Voice AI hits the dealership floor",
        url="https://example.com/voice-ai",
        publisher="example.com",
        published_date=date(2026, 5, 10),
        snippet="Voice agents are now answering service calls...",
        section="Customer Experience",
    )


def _tool_use_block(tool_input: dict) -> MagicMock:
    block = MagicMock()
    block.type = "tool_use"
    block.name = TOOL_NAME
    block.input = tool_input
    return block


def _text_block(text: str) -> MagicMock:
    block = MagicMock()
    block.type = "text"
    block.text = text
    return block


def _fake_response(blocks: list, stop_reason: str = "tool_use") -> MagicMock:
    response = MagicMock()
    response.content = blocks
    response.stop_reason = stop_reason
    return response


def _patch_anthropic(response: MagicMock):
    """Return a context-manager patch on services.blog_writer.anthropic.Anthropic.

    The mocked client's messages.create() returns the supplied response.
    """
    patcher = patch("services.blog_writer.anthropic.Anthropic")
    mock_class = patcher.start()
    mock_client = MagicMock()
    mock_client.messages.create.return_value = response
    mock_class.return_value = mock_client
    return patcher, mock_client


def test_happy_path_returns_validated_post(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    response = _fake_response([_tool_use_block(VALID_TOOL_INPUT)])
    patcher, mock_client = _patch_anthropic(response)
    try:
        post = generate_post([_article()])
    finally:
        patcher.stop()

    assert isinstance(post, GeneratedPost)
    assert post.slug == "voice-agents-reshape-service-drive"
    assert post.tags == ["Voice AI", "CRM"]
    assert post.story_type == "Field Report"
    assert post.sources[0].url == "https://example.com/voice-ai"

    create_kwargs = mock_client.messages.create.call_args.kwargs
    assert create_kwargs["model"] == "claude-sonnet-5"
    assert create_kwargs["extra_body"] == {"thinking": {"type": "disabled"}}
    assert create_kwargs["tools"] == [SUBMIT_POST_TOOL]
    assert create_kwargs["tool_choice"] == {"type": "tool", "name": TOOL_NAME}


def test_missing_tool_use_block_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    response = _fake_response(
        [_text_block("I refuse to call the tool.")], stop_reason="end_turn"
    )
    patcher, _ = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="did not call"):
            generate_post([_article()])
    finally:
        patcher.stop()


def test_invalid_tag_value_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    bad_input = {**VALID_TOOL_INPUT, "tags": ["Voice AI", "Bogus Tag"]}
    response = _fake_response([_tool_use_block(bad_input)])
    patcher, _ = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="validation"):
            generate_post([_article()])
    finally:
        patcher.stop()


def test_zero_tags_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    bad_input = {**VALID_TOOL_INPUT, "tags": []}
    response = _fake_response([_tool_use_block(bad_input)])
    patcher, _ = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="validation"):
            generate_post([_article()])
    finally:
        patcher.stop()


def test_too_many_tags_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    bad_input = {
        **VALID_TOOL_INPUT,
        "tags": ["Voice AI", "CRM", "Merchandising"],
    }
    response = _fake_response([_tool_use_block(bad_input)])
    patcher, _ = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="validation"):
            generate_post([_article()])
    finally:
        patcher.stop()


def test_missing_required_field_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    bad_input = {k: v for k, v in VALID_TOOL_INPUT.items() if k != "slug"}
    response = _fake_response([_tool_use_block(bad_input)])
    patcher, _ = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="validation"):
            generate_post([_article()])
    finally:
        patcher.stop()


def test_invalid_slug_pattern_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    bad_input = {**VALID_TOOL_INPUT, "slug": "Not A Slug"}
    response = _fake_response([_tool_use_block(bad_input)])
    patcher, _ = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="validation"):
            generate_post([_article()])
    finally:
        patcher.stop()


# --- multi-format + POV --------------------------------------------------

def _captured_prompt(mock_client) -> str:
    return mock_client.messages.create.call_args.kwargs["messages"][0]["content"]


def test_brief_prompt_carries_format_and_pov(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    response = _fake_response([_tool_use_block(VALID_TOOL_INPUT)])
    patcher, mock_client = _patch_anthropic(response)
    try:
        generate_post([_article()], format="Brief")
    finally:
        patcher.stop()

    prompt = _captured_prompt(mock_client)
    assert "Brief" in prompt
    assert "400 words" in prompt
    assert "Smart Brevity" in prompt
    # Editorial POV baked in.
    assert "operator" in prompt.lower()
    assert "vendor hype" in prompt.lower()


def test_deep_dive_prompt_carries_format(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    response = _fake_response([_tool_use_block(VALID_TOOL_INPUT)])
    patcher, mock_client = _patch_anthropic(response)
    try:
        generate_post([_article()], format="Deep Dive")
    finally:
        patcher.stop()

    prompt = _captured_prompt(mock_client)
    assert "900 words" in prompt
    assert "Multi-source synthesis" in prompt


def test_unsupported_format_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with pytest.raises(BlogWriterError, match="unsupported format"):
        generate_post([_article()], format="Tweet")


# --- story_type ----------------------------------------------------------

def test_story_type_required_in_tool_schema():
    """The post tool must force Claude to classify story_type, using the
    canonical taxonomy values."""
    from taxonomy import STORY_TYPES

    schema = SUBMIT_POST_TOOL["input_schema"]
    assert "story_type" in schema["required"]
    assert schema["properties"]["story_type"]["enum"] == list(STORY_TYPES)


def test_story_type_literal_matches_taxonomy():
    """schemas.blog_writer.StoryType must stay in sync with taxonomy.STORY_TYPES."""
    from typing import get_args

    from schemas.blog_writer import StoryType
    from taxonomy import STORY_TYPES

    assert list(get_args(StoryType)) == list(STORY_TYPES)


def test_invalid_story_type_raises(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    bad_input = {**VALID_TOOL_INPUT, "story_type": "Hot Take"}
    response = _fake_response([_tool_use_block(bad_input)])
    patcher, _ = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="validation"):
            generate_post([_article()])
    finally:
        patcher.stop()


# --- SDK compatibility ----------------------------------------------------

def test_create_kwargs_exist_on_installed_sdk():
    """The other tests mock the Anthropic client, which accepts ANY kwarg —
    so a param the pinned SDK doesn't support (e.g. `thinking` on 0.40.0)
    passes tests and TypeErrors in production. Pin every kwarg we pass to
    the real method signature."""
    import inspect

    import anthropic

    sig = inspect.signature(anthropic.resources.messages.Messages.create)
    for kwarg in ("model", "max_tokens", "tools", "tool_choice", "messages", "extra_body"):
        assert kwarg in sig.parameters, f"{kwarg!r} not accepted by installed anthropic SDK"


# --- retries (2026-12-07: Claude omitted meta_description, the run died) ---

def _patch_anthropic_sequence(responses: list):
    """Like _patch_anthropic, but messages.create() returns each response in turn."""
    patcher = patch("services.blog_writer.anthropic.Anthropic")
    mock_class = patcher.start()
    mock_client = MagicMock()
    mock_client.messages.create.side_effect = responses
    mock_class.return_value = mock_client
    return patcher, mock_client


def test_missing_field_is_retried_and_recovers(monkeypatch):
    """The exact Dec 7 failure: first response lacks meta_description, second is fine."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    incomplete = {k: v for k, v in VALID_TOOL_INPUT.items() if k != "meta_description"}
    patcher, mock_client = _patch_anthropic_sequence(
        [
            _fake_response([_tool_use_block(incomplete)]),
            _fake_response([_tool_use_block(VALID_TOOL_INPUT)]),
        ]
    )
    try:
        post = generate_post([_article()], format="Brief")
    finally:
        patcher.stop()

    assert post.meta_description == VALID_TOOL_INPUT["meta_description"]
    assert mock_client.messages.create.call_count == 2


def test_missing_tool_call_is_retried_and_recovers(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    patcher, mock_client = _patch_anthropic_sequence(
        [
            _fake_response([_text_block("no tool")], stop_reason="end_turn"),
            _fake_response([_tool_use_block(VALID_TOOL_INPUT)]),
        ]
    )
    try:
        post = generate_post([_article()])
    finally:
        patcher.stop()

    assert post.slug == VALID_TOOL_INPUT["slug"]
    assert mock_client.messages.create.call_count == 2


def test_gives_up_after_max_attempts(monkeypatch):
    from services.blog_writer import MAX_ATTEMPTS

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    incomplete = {k: v for k, v in VALID_TOOL_INPUT.items() if k != "meta_description"}
    response = _fake_response([_tool_use_block(incomplete)])
    patcher, mock_client = _patch_anthropic(response)
    try:
        with pytest.raises(BlogWriterError, match="meta_description"):
            generate_post([_article()])
    finally:
        patcher.stop()

    assert mock_client.messages.create.call_count == MAX_ATTEMPTS


def test_api_errors_are_not_retried_by_the_writer(monkeypatch):
    """API errors are the SDK's job (it retries them itself); the writer's loop
    must not multiply them."""
    import anthropic

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    patcher, mock_client = _patch_anthropic_sequence(
        [anthropic.APIConnectionError(request=MagicMock())]
    )
    try:
        with pytest.raises(anthropic.APIConnectionError):
            generate_post([_article()])
    finally:
        patcher.stop()

    assert mock_client.messages.create.call_count == 1


def test_roundup_missing_field_is_retried_and_recovers(monkeypatch):
    from services.blog_writer import ROUNDUP_TOOL_NAME, generate_roundup

    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    draft = {
        "title": "This Week",
        "slug": "weekly-roundup",
        "summary": "s",
        "meta_description": "m",
        "body": "b",
        "tags": ["Voice AI"],
    }

    def roundup_response(tool_input: dict) -> MagicMock:
        block = _tool_use_block(tool_input)
        block.name = ROUNDUP_TOOL_NAME
        return _fake_response([block])

    incomplete = {k: v for k, v in draft.items() if k != "meta_description"}
    patcher, mock_client = _patch_anthropic_sequence(
        [roundup_response(incomplete), roundup_response(draft)]
    )
    try:
        result = generate_roundup(
            [{"title": "A", "summary": "s", "section": "CRM & Marketing", "slug": "a"}]
        )
    finally:
        patcher.stop()

    assert result.meta_description == "m"
    assert mock_client.messages.create.call_count == 2


# --- strict tool mode -----------------------------------------------------

def _walk(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for item in node:
            yield from _walk(item)


@pytest.mark.parametrize("tool_name", ["post", "roundup"])
def test_tools_are_strict_and_strict_compatible(tool_name):
    from services.blog_writer import SUBMIT_ROUNDUP_TOOL

    tool = SUBMIT_POST_TOOL if tool_name == "post" else SUBMIT_ROUNDUP_TOOL
    schema = tool["input_schema"]

    assert tool["strict"] is True
    assert "meta_description" in schema["required"]
    for node in _walk(schema):
        if node.get("type") == "object":
            assert node.get("additionalProperties") is False
    keywords = set()
    for node in _walk(schema):
        keywords |= {k for k in node if k not in ("properties", "$defs")}
    assert not keywords & {"minLength", "maxLength", "pattern", "maxItems", "default"}


def test_pydantic_still_enforces_rules_dropped_from_strict_schema():
    """Strict mode drops slug pattern / tag max / min lengths from what the API
    sees — the Pydantic model must still catch them (and trigger a retry)."""
    from pydantic import ValidationError

    for bad in (
        {"slug": "Not A Slug"},
        {"tags": ["Voice AI", "CRM", "Merchandising"]},
        {"title": ""},
    ):
        with pytest.raises(ValidationError):
            GeneratedPost.model_validate({**VALID_TOOL_INPUT, **bad})


def test_installed_sdk_sends_strict_flag_on_the_wire(monkeypatch):
    """The pinned SDK (0.40.0) predates `strict`. Mocks accept anything, so
    send a real request through the real SDK into a fake transport and check
    the JSON body actually carries `strict: true`."""
    import json as _json

    import anthropic
    import httpx

    captured: dict = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["body"] = _json.loads(request.content)
        return httpx.Response(
            200,
            json={
                "id": "msg_test",
                "type": "message",
                "role": "assistant",
                "model": "claude-sonnet-5",
                "content": [
                    {
                        "type": "tool_use",
                        "id": "toolu_test",
                        "name": TOOL_NAME,
                        "input": VALID_TOOL_INPUT,
                    }
                ],
                "stop_reason": "tool_use",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    real_client = anthropic.Anthropic(
        api_key="test-key", http_client=httpx.Client(transport=httpx.MockTransport(handler))
    )
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key")
    with patch("services.blog_writer.anthropic.Anthropic", return_value=real_client):
        post = generate_post([_article()])

    assert post.slug == VALID_TOOL_INPUT["slug"]
    sent_tool = captured["body"]["tools"][0]
    assert sent_tool["strict"] is True
    assert sent_tool["input_schema"]["additionalProperties"] is False
    assert captured["body"]["thinking"] == {"type": "disabled"}
