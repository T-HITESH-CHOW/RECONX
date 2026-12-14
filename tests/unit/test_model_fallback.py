from __future__ import annotations

from reconx.ai.config import AISettings
from reconx.ai.provider import select_working_free_model


def entry(model_id, price="0", context=128000):
    return {
        "id": model_id,
        "name": f"Model {model_id}",
        "description": "",
        "context_length": context,
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "pricing": {"prompt": price, "completion": price, "request": price},
        "supported_parameters": ["response_format"],
        "top_provider": {"is_moderated": True},
    }


class Checker:
    def __init__(self, fail=()):
        self.fail = set(fail)
        self.calls: list[str] = []

    def validate_model(self, model_id, *, entries=None):
        self.calls.append(model_id)
        if model_id in self.fail:
            from reconx.ai.provider import AIError

            raise AIError("model unavailable")
        return {"ok": True, "model": model_id, "latency_ms": 1}


def test_fallback_selects_only_free_validated_model(monkeypatch):
    entries = [entry("paid/model", "1"), entry("free/a"), entry("free/b")]
    monkeypatch.setattr("reconx.ai.models.fetch_model_catalogue", lambda base_url: entries)
    checker = Checker(fail={"free/a"})
    settings = AISettings(enabled=True, api_key="key", model="free/old", model_mode="auto")

    selected = select_working_free_model(
        settings, failed_model="free/old", entries=entries, client=checker, limit=2
    )

    assert selected is not None
    updated, validation = selected
    assert updated.model == "free/b"
    assert updated.model_mode == "auto"
    assert validation["model"] == "free/b"
    assert all("paid" not in model for model in checker.calls)


def test_fallback_returns_none_when_only_paid_models_remain(monkeypatch):
    entries = [entry("paid/model", "1")]
    monkeypatch.setattr("reconx.ai.models.fetch_model_catalogue", lambda base_url: entries)
    settings = AISettings(enabled=True, api_key="key", model="free/old", model_mode="auto")
    assert (
        select_working_free_model(
            settings, failed_model="free/old", entries=entries, client=Checker()
        )
        is None
    )


def test_fallback_does_not_retry_the_failed_model(monkeypatch):
    entries = [entry("free/old")]
    monkeypatch.setattr("reconx.ai.models.fetch_model_catalogue", lambda base_url: entries)
    settings = AISettings(enabled=True, api_key="key", model="free/old", model_mode="auto")
    checker = Checker()
    assert (
        select_working_free_model(
            settings, failed_model="free/old", entries=entries, client=checker
        )
        is None
    )
    assert checker.calls == []
