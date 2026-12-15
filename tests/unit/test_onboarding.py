from __future__ import annotations

from pathlib import Path

from reconx.ai.config import load_ai_settings
from reconx.ai.onboarding import (
    configure_ai,
    first_run_needed,
    key_is_plausible,
)
from reconx.ai.provider import AIError, OpenRouterClient
from reconx.config.settings import Settings

GOOD_KEY = "sk-or-v1-" + "a" * 24


def settings_without_db(tmp_path: Path) -> Settings:
    return Settings.model_validate({"app": {"workspace": str(tmp_path / "workspace")}})


def free_entry(model_id="vendor/model", **extra):
    data = {
        "id": model_id,
        "name": "Free test model",
        "description": "security reasoning agent",
        "context_length": 128000,
        "architecture": {"input_modalities": ["text"], "output_modalities": ["text"]},
        "pricing": {"prompt": "0", "completion": "0", "request": "0"},
        "supported_parameters": ["response_format", "tools", "reasoning"],
        "top_provider": {"is_moderated": True},
    }
    data.update(extra)
    return data


def test_key_format_check():
    assert key_is_plausible(GOOD_KEY)
    assert not key_is_plausible("short")
    assert not key_is_plausible("sk-or- key with spaces")


def test_first_run_is_required_only_without_existing_setup(tmp_path):
    settings = settings_without_db(tmp_path)
    env = tmp_path / ".env"
    assert first_run_needed(settings, env) is True

    env.write_text("AI_ENABLED=false\n", encoding="utf-8")
    assert first_run_needed(settings, env) is False

    env.write_text("AI_ENABLED=true\n", encoding="utf-8")
    assert first_run_needed(settings, env) is True

    env.write_text(
        f"AI_ENABLED=true\nOPENROUTER_API_KEY={GOOD_KEY}\nOPENROUTER_MODEL=v/m\n", encoding="utf-8"
    )
    assert first_run_needed(settings, env) is False


def test_existing_database_skips_first_run(tmp_path):
    settings = settings_without_db(tmp_path)
    settings.workspace.ensure()
    settings.workspace.db_path.write_bytes(b"existing")
    assert first_run_needed(settings, tmp_path / ".env") is False


def test_ai_disabled_path_writes_completion(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    monkeypatch.setattr("typer.prompt", lambda *a, **k: "2")
    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_ENABLED=false" in text
    assert "AI_SETUP_COMPLETED=true" in text


def test_auto_selection_saves_free_model_and_hides_key(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    entries = [free_entry()]
    prompts = iter(["1", GOOD_KEY, "1"])
    seen: list[dict] = []

    def prompt(_message, **kwargs):
        seen.append(kwargs)
        return next(prompts)

    monkeypatch.setattr("typer.confirm", lambda *a, **k: True)
    monkeypatch.setattr("typer.prompt", prompt)
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", lambda: entries)
    monkeypatch.setattr(
        OpenRouterClient,
        "validate_model",
        lambda self, model_id, entries=None: {"ok": True, "model": model_id, "latency_ms": 4},
    )

    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_ENABLED=true" in text
    assert "AI_SETUP_COMPLETED=true" in text
    assert "AI_MODEL_MODE=auto" in text
    assert "OPENROUTER_MODEL=vendor/model" in text
    assert GOOD_KEY in text
    assert any(call.get("hide_input") is True for call in seen)
    assert seen[0].get("hide_input") is not True
    assert env.stat().st_mode & 0o777 == 0o600
    loaded = load_ai_settings(env)
    assert loaded.api_key == GOOD_KEY
    assert "api_key" not in loaded.public_dict() or loaded.public_dict()["api_key"] == "set"


def test_manual_selection_shows_list_and_saves_pinned_model(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    entries = [free_entry("vendor/first"), free_entry("vendor/second")]
    prompts = iter(["1", GOOD_KEY, "2", "1"])
    monkeypatch.setattr("typer.confirm", lambda *a, **k: True)
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(prompts))
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", lambda: entries)
    monkeypatch.setattr(
        OpenRouterClient,
        "validate_model",
        lambda self, model_id, entries=None: {"ok": True, "model": model_id, "latency_ms": 2},
    )
    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_MODEL_MODE=manual" in text
    assert "OPENROUTER_MODEL=vendor/first" in text


def test_router_choice_is_saved_as_a_separate_mode(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    entries = [free_entry()]
    prompts = iter(["1", GOOD_KEY, "2", "0"])
    monkeypatch.setattr("typer.confirm", lambda *a, **k: True)
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(prompts))
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", lambda: entries)
    monkeypatch.setattr(
        OpenRouterClient,
        "validate_model",
        lambda self, model_id, entries=None: {"ok": True, "model": model_id, "latency_ms": 2},
    )
    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_MODEL_MODE=router" in text
    assert "OPENROUTER_MODEL=openrouter/free" in text


def test_keyring_reference_is_saved_instead_of_the_key(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    entries = [free_entry()]
    prompts = iter(["1", GOOD_KEY, "1"])
    monkeypatch.setattr("typer.confirm", lambda *a, **k: True)
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(prompts))
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", lambda: entries)
    monkeypatch.setattr(
        OpenRouterClient,
        "validate_model",
        lambda self, model_id, entries=None: {"ok": True, "model": model_id, "latency_ms": 1},
    )
    monkeypatch.setattr(
        "reconx.ai.onboarding.store_secret",
        lambda key: ("keyring:default", ""),
    )
    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "OPENROUTER_API_KEY_REF=keyring:default" in text
    assert GOOD_KEY not in text


def test_discovery_failure_skips_ai(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    prompts = iter(["1", GOOD_KEY])
    monkeypatch.setattr("typer.confirm", lambda *a, **k: True)
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(prompts))
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", lambda: None)

    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_ENABLED=false" in text
    assert "AI_SETUP_COMPLETED=true" in text


def test_invalid_key_skips_ai(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    answers = iter(["1", "not-a-key", "not-a-key", "not-a-key"])
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(answers))
    assert configure_ai(env, first_run=True) is True
    assert "AI_ENABLED=false" in env.read_text(encoding="utf-8")


def test_rejected_key_offers_continue_without_ai(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    entries = [free_entry()]
    prompts = iter(["1", GOOD_KEY, "1"])
    monkeypatch.setattr("typer.confirm", lambda *a, **k: False)
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(prompts))
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", lambda: entries)

    def reject(self, model_id, entries=None):
        raise AIError(
            "model validation failed: the API key was rejected. Check OPENROUTER_API_KEY."
        )

    monkeypatch.setattr(OpenRouterClient, "validate_model", reject)
    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_ENABLED=false" in text
    assert "AI_SETUP_COMPLETED=true" in text
    assert GOOD_KEY not in text


def test_rejected_key_can_retry_with_a_new_key(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    entries = [free_entry()]
    new_key = "sk-or-v1-" + "b" * 24
    prompts = iter(["1", GOOD_KEY, "1", "1", new_key, "1"])
    monkeypatch.setattr("typer.confirm", lambda *a, **k: True)
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(prompts))
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", lambda: entries)

    def validate(self, model_id, entries=None):
        if self.settings.api_key != new_key:
            raise AIError(
                "model validation failed: the API key was rejected. Check OPENROUTER_API_KEY."
            )
        return {"ok": True, "model": model_id, "latency_ms": 1}

    monkeypatch.setattr(OpenRouterClient, "validate_model", validate)
    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_ENABLED=true" in text
    assert "OPENROUTER_MODEL=vendor/model" in text
    assert new_key in text
    assert GOOD_KEY not in text


def test_paid_model_at_revalidation_is_not_saved(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    free = [free_entry()]
    paid = [free_entry(pricing={"prompt": "1", "completion": "1"})]
    calls = {"n": 0}

    def catalogue():
        calls["n"] += 1
        return free if calls["n"] == 1 else paid

    prompts = iter(["1", GOOD_KEY, "1"])
    monkeypatch.setattr("typer.confirm", lambda *a, **k: True)
    monkeypatch.setattr("typer.prompt", lambda *a, **k: next(prompts))
    monkeypatch.setattr("reconx.ai.onboarding._catalogue", catalogue)
    monkeypatch.setattr(
        OpenRouterClient,
        "validate_model",
        lambda self, model_id, entries=None: {"ok": True, "model": model_id, "latency_ms": 1},
    )

    assert configure_ai(env, first_run=True) is True
    text = env.read_text(encoding="utf-8")
    assert "AI_ENABLED=false" in text
    assert "OPENROUTER_MODEL=vendor/model" not in text
