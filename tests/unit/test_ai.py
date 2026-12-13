from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from reconx.ai.config import AISettings, load_ai_settings, update_env_file
from reconx.ai.context import SYSTEM_PROMPT, build_user_prompt
from reconx.ai.provider import AIError, OpenRouterClient, extract_json
from reconx.ai.schemas import Analysis, ProposedAction


class FakeModels:
    def __init__(self, ids=("vendor/model",), pricing=None):
        self.ids = ids
        self.pricing = pricing

    def list(self):
        return SimpleNamespace(
            data=[SimpleNamespace(id=item, pricing=self.pricing) for item in self.ids]
        )


class FakeChat:
    def __init__(self, payload=None, error: Exception | None = None, sequence=None):
        self.payload = payload
        self.error = error
        self.sequence = list(sequence or [])
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.sequence:
            item = self.sequence.pop(0)
            if isinstance(item, Exception):
                raise item
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content=item))],
                usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20, total_tokens=30),
            )
        if self.error:
            raise self.error
        return SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(self.payload)))],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20, total_tokens=30),
        )


class FakeClient:
    def __init__(self, payload=None, error=None, models=("vendor/model",)):
        self.models = FakeModels(models)
        self.chat = SimpleNamespace(completions=FakeChat(payload, error))


def client_with(payload=None, error=None, models=("vendor/model",)) -> OpenRouterClient:
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    return OpenRouterClient(settings, client=FakeClient(payload, error, models))


def test_proposed_action_rejects_unknown_tool():
    with pytest.raises(ValidationError):
        ProposedAction(tool="curl", target="example.com")


def test_proposed_action_rejects_shell_options():
    with pytest.raises(ValidationError):
        ProposedAction(tool="nuclei", target="example.com", options={"extra_args": "-x"})


def test_proposed_action_accepts_known_options():
    action = ProposedAction(
        tool="nuclei", target="https://example.com", risk="intrusive", options={"severity": "high"}
    )
    assert action.tool == "nuclei"


def test_analysis_defaults_are_empty():
    analysis = Analysis.model_validate({})
    assert analysis.proposals == []
    assert analysis.summary == ""


def test_extract_json_variants():
    assert extract_json('{"a": 1}') == {"a": 1}
    assert extract_json('```json\n{"a": 2}\n```') == {"a": 2}
    assert extract_json('text before {"a": 3} text after') == {"a": 3}
    with pytest.raises(AIError):
        extract_json("no json here")


def test_extract_json_repairs_trailing_commas():
    assert extract_json('{"a": 1, "b": [2, 3,],}') == {"a": 1, "b": [2, 3]}


def test_env_file_roundtrip(tmp_path):
    path = tmp_path / ".env"
    path.write_text("AI_ENABLED=false\nCUSTOM=keep\n", encoding="utf-8")
    update_env_file({"AI_ENABLED": "true", "OPENROUTER_MODEL": "vendor/model"}, path)
    content = path.read_text()
    assert "AI_ENABLED=true" in content
    assert "CUSTOM=keep" in content
    assert "OPENROUTER_MODEL=vendor/model" in content
    assert oct(path.stat().st_mode)[-3:] == "600"


def test_load_ai_settings_from_env(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_ENABLED", raising=False)
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    env = tmp_path / ".env"
    env.write_text(
        "AI_ENABLED=true\nOPENROUTER_API_KEY=test-key-not-a-secret\nOPENROUTER_MODEL=v/m\n",
        encoding="utf-8",
    )
    settings = load_ai_settings(env)
    assert settings.enabled and settings.configured
    assert settings.public_dict()["api_key"] != settings.api_key


def test_ai_disabled_by_default(tmp_path, monkeypatch):
    monkeypatch.delenv("AI_ENABLED", raising=False)
    settings = load_ai_settings(tmp_path / "missing.env")
    assert settings.enabled is False
    assert settings.ready is False


def test_missing_key_is_a_clear_error():
    with pytest.raises(AIError, match="OPENROUTER_API_KEY"):
        OpenRouterClient(AISettings(enabled=True, api_key="", model="vendor/model"))


def test_connection_reports_model_availability():
    result = client_with().test_connection()
    assert result["ok"] is True
    assert result["model_available"] is True
    assert result["models_seen"] == 1


def test_connection_reports_unknown_model():
    result = client_with(models=("other/model",)).test_connection()
    assert result["model_available"] is False


def test_connection_reports_a_free_model():
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    client = OpenRouterClient(
        settings,
        client=SimpleNamespace(models=FakeModels(pricing={"prompt": "0", "completion": "0"})),
    )
    result = client.test_connection()
    assert result["free"] is True


def test_connection_reports_a_paid_model():
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    client = OpenRouterClient(
        settings,
        client=SimpleNamespace(
            models=FakeModels(pricing={"prompt": "0.000001", "completion": "0.000002"})
        ),
    )
    assert client.test_connection()["free"] is False


def test_analyze_builds_request_and_validates():
    payload = {
        "summary": "Two hosts are live.",
        "observations": ["nginx on www"],
        "gaps": ["no crawl targets"],
        "tool_failures": [],
        "next_steps": ["crawl the site"],
        "proposals": [
            {
                "tool": "katana",
                "target": "https://www.example.com",
                "risk": "active",
                "reason": "crawl",
            }
        ],
    }
    client = client_with(payload)
    analysis, usage = client.analyze(SYSTEM_PROMPT, "<evidence>{}</evidence>")
    assert analysis.proposals[0].tool == "katana"
    assert usage["total_tokens"] == 30
    request = client._client().chat.completions.calls[0]  # noqa: SLF001
    assert request["model"] == "vendor/model"
    assert request["messages"][0]["role"] == "system"
    assert request["temperature"] == 0.2


def test_analyze_rejects_invalid_tool():
    payload = {"summary": "", "proposals": [{"tool": "metasploit", "target": "example.com"}]}
    with pytest.raises(AIError):
        client_with(payload).analyze(SYSTEM_PROMPT, "evidence")


def test_analyze_wraps_transport_error():
    with pytest.raises(AIError, match="OpenRouter request failed"):
        client_with(error=RuntimeError("connection refused")).analyze(SYSTEM_PROMPT, "evidence")


def test_analyze_retries_a_malformed_reply_once():
    payload = {"summary": "ok", "proposals": []}
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=2
    )
    chat = FakeChat(sequence=["not json", json.dumps(payload)])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    analysis, usage = client.analyze(SYSTEM_PROMPT, "evidence")
    assert analysis.summary == "ok"
    assert usage["attempts"] == 2
    assert len(chat.calls) == 2
    assert "Reply again" in chat.calls[1]["messages"][1]["content"]


def test_analyze_stops_after_the_attempt_limit():
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=2
    )
    chat = FakeChat(sequence=["no json", "still no json"])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    with pytest.raises(AIError, match="after 2 attempts"):
        client.analyze(SYSTEM_PROMPT, "evidence")
    assert len(chat.calls) == 2


def test_analyze_does_not_retry_an_authentication_error():
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=3
    )
    chat = FakeChat(sequence=[RuntimeError("401 unauthorized")])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    with pytest.raises(AIError, match="401"):
        client.analyze(SYSTEM_PROMPT, "evidence")
    assert len(chat.calls) == 1


def test_analyze_waits_between_retries(monkeypatch):
    import reconx.ai.provider as provider

    waits: list[float] = []
    monkeypatch.setattr(provider.time, "sleep", lambda seconds: waits.append(seconds))
    payload = {"summary": "ok"}
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=3
    )
    chat = FakeChat(sequence=["no json", "still no json", json.dumps(payload)])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    analysis, usage = client.analyze(SYSTEM_PROMPT, "evidence")
    assert analysis.summary == "ok"
    assert usage["attempts"] == 3
    assert waits == [0.5, 1.0]


def test_rate_limit_and_timeout_are_retried(monkeypatch):
    import reconx.ai.provider as provider

    monkeypatch.setattr(provider.time, "sleep", lambda seconds: None)
    payload = {"summary": "ok"}
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=3
    )
    chat = FakeChat(
        sequence=[
            RuntimeError("429 rate limit exceeded"),
            RuntimeError("Request timed out."),
            json.dumps(payload),
        ]
    )
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    analysis, usage = client.analyze(SYSTEM_PROMPT, "evidence")
    assert analysis.summary == "ok"
    assert usage["attempts"] == 3


def test_invalid_schema_is_repaired_on_the_next_attempt(monkeypatch):
    import reconx.ai.provider as provider

    monkeypatch.setattr(provider.time, "sleep", lambda seconds: None)
    good = {"summary": "ok", "proposals": []}
    bad = {"summary": "ok", "proposals": [{"tool": "curl", "target": "example.com"}]}
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=2
    )
    chat = FakeChat(sequence=[json.dumps(bad), json.dumps(good)])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    analysis, usage = client.analyze(SYSTEM_PROMPT, "evidence")
    assert analysis.proposals == []
    assert usage["attempts"] == 2
    assert "Reply again" in chat.calls[1]["messages"][1]["content"]


def test_unknown_model_is_reported():
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="missing/model")
    result = OpenRouterClient(
        settings, client=SimpleNamespace(models=FakeModels(("other/model",)))
    ).test_connection()
    assert result["ok"] is True
    assert result["model_available"] is False


def test_evidence_is_fenced_and_capped():
    prompt = build_user_prompt({"assets": ["x"] * 50000})
    assert "<evidence>" in prompt and "</evidence>" in prompt
    assert len(prompt) <= 60_200
    assert "untrusted data" in SYSTEM_PROMPT
