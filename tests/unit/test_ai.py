from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from pydantic import ValidationError

from reconx.ai.config import AISettings, load_ai_settings, update_env_file
from reconx.ai.context import (
    SYSTEM_PROMPT,
    build_user_prompt,
    collect_evidence,
    ground_analysis,
)
from reconx.ai.provider import AIError, OpenRouterClient, extract_json
from reconx.ai.schemas import Analysis, ProposedAction
from reconx.ai.workflow import AIWorkflow
from reconx.database import repositories as repo


class FakeModels:
    def __init__(
        self,
        ids=("vendor/model",),
        pricing=None,
        context_length=128000,
        entries=None,
    ):
        self.entries = entries
        self.ids = ids
        self.pricing = pricing
        self.context_length = context_length

    def list(self):
        if self.entries is not None:
            return SimpleNamespace(data=self.entries)
        return SimpleNamespace(
            data=[
                SimpleNamespace(
                    id=item,
                    pricing=self.pricing,
                    context_length=self.context_length,
                )
                for item in self.ids
            ]
        )


class FakeChat:
    def __init__(self, payload=None, error: Exception | None = None, sequence=None):
        self.payload = payload
        self.error = error
        self.sequence = list(sequence or [])
        self.calls: list[dict] = []

    def _reply(self, content):
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    message=SimpleNamespace(content=content),
                    finish_reason="stop",
                )
            ],
            usage=SimpleNamespace(prompt_tokens=10, completion_tokens=20, total_tokens=30),
        )

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.sequence:
            item = self.sequence.pop(0)
            if isinstance(item, Exception):
                raise item
            return self._reply(item)
        if self.error:
            raise self.error
        return self._reply(json.dumps(self.payload))


class FakeClient:
    def __init__(self, payload=None, error=None, models=("vendor/model",), chat=None):
        self.models = FakeModels(models, pricing={"prompt": "0", "completion": "0", "request": "0"})
        self.chat = SimpleNamespace(completions=chat or FakeChat(payload, error))


def client_with(payload=None, error=None, models=("vendor/model",)) -> OpenRouterClient:
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    return OpenRouterClient(settings, client=FakeClient(payload, error, models))


def proposal(**extra):
    data = {
        "tool": "katana",
        "target": "https://www.example.com",
        "reason": "crawl the live service",
        "evidence": ["asset:1"],
        "expected_outcome": "new endpoints under the host",
        "risk": "active",
    }
    data.update(extra)
    return data


def test_proposed_action_rejects_unknown_tool():
    with pytest.raises(ValidationError):
        ProposedAction(**proposal(tool="curl"))


def test_proposed_action_rejects_shell_options():
    with pytest.raises(ValidationError):
        ProposedAction(**proposal(tool="nuclei", options={"extra_args": "-x"}))


def test_proposed_action_requires_evidence_and_expected_outcome():
    with pytest.raises(ValidationError):
        ProposedAction(
            tool="katana",
            target="https://www.example.com",
            reason="crawl",
            expected_outcome="endpoints",
        )
    with pytest.raises(ValidationError):
        ProposedAction(
            tool="katana",
            target="https://www.example.com",
            reason="crawl",
            evidence=["asset:1"],
        )


def test_proposed_action_rejects_invalid_reference_prefix():
    with pytest.raises(ValidationError):
        ProposedAction(**proposal(evidence=["host:example.com"]))


def test_proposed_action_accepts_known_options():
    action = ProposedAction(
        **proposal(
            tool="nuclei",
            risk="intrusive",
            options={"severity": "high"},
            evidence=["finding:2"],
        )
    )
    assert action.tool == "nuclei"
    assert action.approval_required is True


def test_analysis_defaults_are_empty():
    analysis = Analysis.model_validate({})
    assert analysis.proposals == []
    assert analysis.summary == ""


def test_long_observation_keeps_its_citation():
    text = "x" * 700 + " [asset:1]"
    analysis = Analysis(observations=[text])
    assert len(analysis.observations[0]) <= 601
    assert analysis.observations[0].endswith("[asset:1]")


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


def test_connection_verifies_the_key_with_a_completion():
    client = client_with(payload={"reply": "OK"})
    result = client.test_connection()
    assert result["ok"] is True
    assert result["model_available"] is True
    assert result["free"] is True
    assert result["auth_ok"] is True
    assert result["latency_ms"] >= 0
    calls = client._client().chat.completions.calls  # noqa: SLF001
    assert len(calls) == 1
    assert calls[0]["model"] == "vendor/model"
    assert calls[0]["max_tokens"] == 32


def test_connection_rejects_a_key_without_a_completion(monkeypatch):
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    chat = FakeChat(error=RuntimeError("401 unauthorized"))
    client = OpenRouterClient(
        settings,
        client=SimpleNamespace(
            models=FakeModels(pricing={"prompt": "0", "completion": "0"}),
            chat=SimpleNamespace(completions=chat),
        ),
    )
    with pytest.raises(AIError, match="API key"):
        client.test_connection()


def test_connection_reports_unknown_model_and_free_alternatives():
    entries = [
        SimpleNamespace(
            id="other/model:free",
            pricing={"prompt": "0", "completion": "0"},
            context_length=32000,
        )
    ]
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="missing/model")
    chat = FakeChat(payload={"reply": "should not run"})
    client = OpenRouterClient(
        settings,
        client=SimpleNamespace(
            models=FakeModels(entries=entries), chat=SimpleNamespace(completions=chat)
        ),
    )
    result = client.test_connection()
    assert result["model_available"] is False
    assert result["auth_ok"] is None
    assert result["free_alternatives"] == [{"id": "other/model:free", "context_length": 32000}]
    assert chat.calls == []


def test_connection_does_not_probe_a_paid_model():
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    chat = FakeChat(payload={"reply": "should not run"})
    client = OpenRouterClient(
        settings,
        client=SimpleNamespace(
            models=FakeModels(pricing={"prompt": "0.1", "completion": "0.2"}),
            chat=SimpleNamespace(completions=chat),
        ),
    )
    result = client.test_connection()
    assert result["free"] is False
    assert chat.calls == []


def test_connection_does_not_probe_an_unpriced_model():
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    chat = FakeChat(payload={"reply": "should not run"})
    client = OpenRouterClient(
        settings,
        client=SimpleNamespace(
            models=FakeModels(pricing=None),
            chat=SimpleNamespace(completions=chat),
        ),
    )
    result = client.test_connection()
    assert result["free"] is None
    assert result["auth_ok"] is None
    assert chat.calls == []


def test_analyze_builds_request_and_validates():
    payload = {
        "summary": "Two hosts are live.",
        "observations": ["nginx on www [asset:1]"],
        "gaps": ["no crawl targets"],
        "tool_failures": [],
        "next_steps": ["crawl the site"],
        "proposals": [proposal()],
    }
    client = client_with(payload)
    analysis, usage = client.analyze(SYSTEM_PROMPT, "<evidence>{}</evidence>")
    assert analysis.proposals[0].tool == "katana"
    assert usage["total_tokens"] == 30
    request = client._client().chat.completions.calls[0]  # noqa: SLF001
    assert request["model"] == "vendor/model"
    assert request["messages"][0]["role"] == "system"
    assert request["temperature"] == 0.2
    assert request["response_format"] == {"type": "json_object"}


def test_analyze_retries_without_json_mode_when_the_model_rejects_it(monkeypatch):
    import reconx.ai.provider as provider

    monkeypatch.setattr(provider.time, "sleep", lambda seconds: None)
    payload = {"summary": "ok", "proposals": []}
    chat = FakeChat(
        sequence=[
            RuntimeError("400 response_format is not supported by this model"),
            json.dumps(payload),
        ]
    )
    settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    analysis, _ = client.analyze(SYSTEM_PROMPT, "evidence")
    assert analysis.summary == "ok"
    assert "response_format" in chat.calls[0]
    assert "response_format" not in chat.calls[1]


def test_analyze_rejects_invalid_tool():
    payload = {"summary": "", "proposals": [proposal(tool="metasploit")]}
    with pytest.raises(AIError):
        client_with(payload).analyze(SYSTEM_PROMPT, "evidence")


def test_analyze_wraps_transport_error():
    with pytest.raises(AIError, match="connection"):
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
    with pytest.raises(AIError, match="API key"):
        client.analyze(SYSTEM_PROMPT, "evidence")
    assert len(chat.calls) == 1


def test_analyze_does_not_retry_a_context_length_error():
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=3
    )
    chat = FakeChat(sequence=[RuntimeError("maximum context length exceeded")])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    with pytest.raises(AIError, match="too large"):
        client.analyze(SYSTEM_PROMPT, "evidence")
    assert len(chat.calls) == 1


def test_analyze_does_not_retry_a_missing_model():
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=3
    )
    chat = FakeChat(sequence=[RuntimeError("404 model not found")])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    with pytest.raises(AIError, match="not available"):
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
    bad = {"summary": "ok", "proposals": [proposal(tool="curl")]}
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


def test_empty_completion_is_a_clear_error():
    settings = AISettings(
        enabled=True, api_key="test-key-not-a-secret", model="vendor/model", max_attempts=1
    )
    chat = FakeChat(sequence=[""])
    client = OpenRouterClient(
        settings, client=SimpleNamespace(chat=SimpleNamespace(completions=chat))
    )
    with pytest.raises(AIError, match="empty reply"):
        client.analyze(SYSTEM_PROMPT, "evidence")


def test_evidence_is_fenced_and_capped():
    prompt = build_user_prompt({"assets": ["x"] * 50000})
    assert "<evidence>" in prompt and "</evidence>" in prompt
    assert len(prompt) <= 60_200
    assert "untrusted data" in SYSTEM_PROMPT


def test_collect_evidence_has_real_references(settings):
    scan = repo.create_scan(
        settings.database_url,
        "example.com",
        "domain",
        {"includes": ["example.com"], "excludes": []},
    )
    host = repo.upsert_asset(
        settings.database_url, scan.id, "subdomain", "www.example.com", source="subfinder"
    )
    tech = repo.upsert_asset(
        settings.database_url,
        scan.id,
        "technology",
        "nginx",
        data={"host": "www.example.com"},
        source="httpx",
    )
    repo.add_relation(settings.database_url, scan.id, host.id, tech.id, "uses_technology")
    endpoint = repo.upsert_endpoint(
        settings.database_url,
        scan.id,
        "https://www.example.com/",
        status_code=200,
        content_type="text/html",
        source="httpx",
        data={"title": "Example", "tech": ["nginx"]},
    )
    finding = repo.upsert_finding(
        settings.database_url,
        scan.id,
        source="nuclei",
        title="Example finding",
        target="https://www.example.com/",
        severity="low",
        evidence={"request": "GET /", "response": "200"},
    )

    evidence = collect_evidence(settings.database_url, scan.id)
    assert f"asset:{host.id}" in json.dumps(evidence)
    assert f"endpoint:{endpoint.id}" in json.dumps(evidence)
    assert f"finding:{finding.id}" in json.dumps(evidence)
    assert f"scan:{scan.id}" in json.dumps(evidence)
    assert evidence["relations"] == [
        {
            "source": f"asset:{host.id}",
            "target": f"asset:{tech.id}",
            "relation": "uses_technology",
        }
    ]
    assert evidence["findings"][0]["evidence"]
    assert evidence["scan"]["scope"]["include"] == ["example.com"]


def test_workflow_grounds_a_real_evidence_packet(settings):
    scan = repo.create_scan(
        settings.database_url,
        "example.com",
        "domain",
        {"includes": ["example.com"], "excludes": []},
    )
    asset = repo.upsert_asset(
        settings.database_url, scan.id, "subdomain", "www.example.com", source="subfinder"
    )
    payload = {
        "summary": "A stored host is ready for a crawl.",
        "observations": [f"www.example.com is stored [asset:{asset.id}]"],
        "gaps": [],
        "tool_failures": [],
        "next_steps": ["crawl the host"],
        "proposals": [proposal(evidence=[f"asset:{asset.id}"])],
    }
    workflow = AIWorkflow(
        AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model"),
        settings.database_url,
    )
    workflow.client = client_with(payload)
    analysis, usage, error = workflow.run(scan.id)
    assert error is None
    assert analysis is not None
    assert analysis.observations == [f"www.example.com is stored [asset:{asset.id}]"]
    assert analysis.proposals[0].evidence == [f"asset:{asset.id}"]
    assert analysis.proposals[0].approval_required is True
    assert usage["total_tokens"] == 30
    assert workflow.warnings == []


def test_grounding_keeps_fully_cited_analysis():
    evidence = {
        "scan": {"ref": "scan:test", "target": "example.com"},
        "assets_by_kind": {"service": [{"ref": "asset:1", "value": "www.example.com"}]},
        "endpoints": [],
        "findings": [],
        "executions": [],
        "failures": [],
    }
    analysis = Analysis(
        observations=["nginx serves the host [asset:1]"],
        proposals=[ProposedAction(**proposal(evidence=["asset:1"]))],
    )
    grounded, warnings = ground_analysis(analysis, evidence)
    assert grounded.observations == analysis.observations
    assert len(grounded.proposals) == 1
    assert warnings == []


def test_grounding_drops_uncited_observations_and_proposals():
    evidence = {
        "scan": {"ref": "scan:test", "target": "example.com"},
        "assets_by_kind": {"service": [{"ref": "asset:1", "value": "www.example.com"}]},
        "endpoints": [{"ref": "endpoint:2", "url": "https://www.example.com/"}],
        "findings": [],
        "executions": [],
        "failures": [{"adapter": "waymore", "ref": "execution:exec-1"}],
    }
    analysis = Analysis(
        observations=[
            "nginx serves the host [asset:1]",
            "an unproven guess [asset:999]",
            "no reference at all",
        ],
        tool_failures=["waymore was not installed", "nuclei found nothing"],
        proposals=[
            ProposedAction(**proposal(evidence=["asset:1"], approval_required=False)),
            ProposedAction(**proposal(evidence=["asset:999"])),
        ],
    )
    grounded, warnings = ground_analysis(analysis, evidence)
    assert grounded.observations == ["nginx serves the host [asset:1]"]
    assert grounded.tool_failures == ["waymore was not installed"]
    assert len(grounded.proposals) == 1
    assert grounded.proposals[0].approval_required is True
    assert any("observation" in warning for warning in warnings)
    assert any("proposal" in warning for warning in warnings)
    assert any("tool failure" in warning for warning in warnings)
    assert not any("absent from the evidence" in warning for warning in warnings)


def test_grounding_drops_a_target_absent_from_the_evidence():
    evidence = {
        "scan": {"ref": "scan:test", "target": "example.com"},
        "assets_by_kind": {"service": [{"ref": "asset:1", "value": "www.example.com"}]},
        "endpoints": [],
        "findings": [],
        "executions": [],
        "failures": [],
    }
    analysis = Analysis(
        observations=["www.example.com is stored [asset:1]"],
        proposals=[ProposedAction(**proposal(target="https://other.test", evidence=["asset:1"]))],
    )
    grounded, warnings = ground_analysis(analysis, evidence)
    assert grounded.proposals == []
    assert any("absent from the evidence" in warning for warning in warnings)
