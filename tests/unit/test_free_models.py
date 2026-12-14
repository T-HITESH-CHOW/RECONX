from __future__ import annotations

import httpx
import pytest

from reconx.ai.models import (
    ModelDiscoveryError,
    fetch_model_catalogue,
    is_eligible_entry,
    rank_free_models,
    select_free_model,
)


def entry(model_id="vendor/free-model", **overrides):
    data = {
        "id": model_id,
        "name": "Free Model",
        "description": "reasoning and security analysis",
        "context_length": 131072,
        "architecture": {
            "input_modalities": ["text"],
            "output_modalities": ["text"],
        },
        "pricing": {"prompt": "0", "completion": "0", "request": "0"},
        "supported_parameters": ["response_format", "tools", "reasoning"],
        "top_provider": {"context_length": 131072, "is_moderated": True},
    }
    data.update(overrides)
    return data


def test_zero_prompt_and_completion_is_required():
    assert is_eligible_entry(entry())
    assert not is_eligible_entry(entry(pricing={"prompt": "0.1", "completion": "0"}))
    assert not is_eligible_entry(entry(pricing={"prompt": "0", "completion": "0.1"}))
    assert not is_eligible_entry(entry(pricing={"prompt": "0", "completion": "0", "request": "1"}))
    assert not is_eligible_entry(entry(pricing=None))


def test_free_suffix_is_not_the_filter():
    paid_with_suffix = entry("vendor/model:free", pricing={"prompt": "1", "completion": "1"})
    free_without_suffix = entry("vendor/model", pricing={"prompt": "0", "completion": "0"})
    assert not is_eligible_entry(paid_with_suffix)
    assert is_eligible_entry(free_without_suffix)


def test_non_text_and_non_chat_models_are_excluded():
    assert not is_eligible_entry(entry("vendor/text-embedding-3"))
    assert not is_eligible_entry(entry("vendor/reranker"))
    assert not is_eligible_entry(entry("vendor/image-gen"))
    assert not is_eligible_entry(entry("google/lyria-3-pro"))
    assert not is_eligible_entry(entry("vendor/musicgen"))
    assert not is_eligible_entry(entry("vendor/speech-tts"))
    assert not is_eligible_entry(entry("vendor/video-generation"))
    assert not is_eligible_entry(entry("openrouter/free"))
    assert not is_eligible_entry(
        entry(architecture={"input_modalities": ["image"], "output_modalities": ["text"]})
    )
    assert not is_eligible_entry(
        entry(architecture={"input_modalities": ["text"], "output_modalities": ["image"]})
    )
    assert not is_eligible_entry(entry(supported_parameters=["tools"]))


def test_ranking_uses_capabilities_and_context_not_parameter_count():
    strong = entry(
        "vendor/reasoning-security",
        name="Security reasoning agent",
        context_length=1_000_000,
        supported_parameters=["structured_outputs", "tools", "reasoning", "tool_choice"],
    )
    weak = entry(
        "vendor/small",
        name="Small chat",
        context_length=8192,
        supported_parameters=["response_format"],
        description="",
    )
    ranked = rank_free_models([weak, strong])
    assert [item.id for item in ranked] == ["vendor/reasoning-security", "vendor/small"]
    assert ranked[0].score > ranked[1].score
    assert "reasoning" in ranked[0].capabilities
    assert ranked[0].pricing == {"prompt": 0.0, "completion": 0.0, "request": 0.0}


def test_selection_can_exclude_the_failed_model():
    entries = [entry("vendor/a"), entry("vendor/b", context_length=64000)]
    ranked = rank_free_models(entries)
    assert select_free_model(entries).id == ranked[0].id
    assert select_free_model(entries, exclude={ranked[0].id}).id == ranked[1].id


def test_catalogue_retrieval_with_a_mock_transport():
    def handler(request):
        assert request.url.path.endswith("/models")
        return httpx.Response(200, json={"data": [entry()]})

    entries = fetch_model_catalogue(transport=httpx.MockTransport(handler))
    assert entries[0]["id"] == "vendor/free-model"


def test_catalogue_failure_is_sanitised():
    def handler(request):
        return httpx.Response(503, json={"error": "upstream unavailable"})

    with pytest.raises(ModelDiscoveryError, match="catalogue failed"):
        fetch_model_catalogue(transport=httpx.MockTransport(handler))


def test_catalogue_requires_a_list():
    def handler(request):
        return httpx.Response(200, json={"data": "not a list"})

    with pytest.raises(ModelDiscoveryError, match="model list"):
        fetch_model_catalogue(transport=httpx.MockTransport(handler))
