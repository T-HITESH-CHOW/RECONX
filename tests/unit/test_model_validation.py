from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from reconx.ai.config import AISettings
from reconx.ai.provider import AIError, OpenRouterClient, ensure_free_selection


def entry(model_id="vendor/free", pricing=None):
    return {
        "id": model_id,
        "name": "Free model",
        "context_length": 64000,
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "pricing": pricing or {"prompt": "0", "completion": "0", "request": "0"},
        "supported_parameters": ["response_format"],
        "top_provider": {"is_moderated": True},
    }


class Chat:
    def __init__(self, content):
        self.content = content
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=self.content),
                    finish_reason="stop",
                )
            ]
        )


def client_with(chat):
    settings = AISettings(enabled=True, api_key="test-key", model="vendor/free")
    return OpenRouterClient(
        settings,
        client=SimpleNamespace(chat=SimpleNamespace(completions=chat)),
    )


VALID = json.dumps(
    {
        "summary": "compatible",
        "observations": [],
        "gaps": [],
        "tool_failures": [],
        "next_steps": [],
        "proposals": [],
    }
)


def test_structured_validation_accepts_a_real_analysis_shape():
    chat = Chat(VALID)
    result = client_with(chat).validate_model("vendor/free", entries=[entry()])
    assert result["ok"] is True
    assert result["router"] is False
    assert chat.calls[0]["response_format"] == {"type": "json_object"}


def test_paid_model_is_rejected_before_any_request():
    chat = Chat(VALID)
    with pytest.raises(AIError, match="not in the current free eligible catalogue"):
        client_with(chat).validate_model(
            "vendor/free", entries=[entry(pricing={"prompt": "1", "completion": "1"})]
        )
    assert chat.calls == []


def test_wrong_schema_is_rejected():
    chat = Chat(json.dumps({"summary": 7, "proposals": "not a list"}))
    with pytest.raises(AIError, match="compatible"):
        client_with(chat).validate_model("vendor/free", entries=[entry()])


def test_empty_validation_reply_is_rejected():
    chat = Chat("")
    with pytest.raises(AIError, match="empty"):
        client_with(chat).validate_model("vendor/free", entries=[entry()])


def test_free_router_is_explicitly_allowed():
    chat = Chat(VALID)
    result = client_with(chat).validate_model("openrouter/free", entries=[])
    assert result["router"] is True


def test_scan_refuses_a_paid_or_unknown_model():
    settings = AISettings(enabled=True, api_key="key", model="vendor/free")
    with pytest.raises(AIError, match="not currently in the free"):
        ensure_free_selection(settings, entries=[])
    with pytest.raises(AIError, match="not currently in the free"):
        ensure_free_selection(settings, entries=[entry(pricing={"prompt": "1", "completion": "1"})])


def test_scan_allows_the_free_router_without_a_pinned_price():
    settings = AISettings(enabled=True, api_key="key", model="openrouter/free")
    assert ensure_free_selection(settings, entries=[]) == {
        "id": "openrouter/free",
        "free": True,
        "router": True,
    }
