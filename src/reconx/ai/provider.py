"""OpenRouter client (OpenAI-compatible API)."""

from __future__ import annotations

import json
import re

from reconx.ai.config import AISettings
from reconx.ai.schemas import Analysis
from reconx.core.errors import ReconxError
from reconx.utils.logging import get_logger
from reconx.utils.redact import redact_text

log = get_logger(__name__)

_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)


class AIError(ReconxError):
    pass


def extract_json(text: str) -> dict:
    """Pull a JSON object out of a model reply."""
    cleaned = text.strip()
    if not cleaned:
        raise AIError("model returned an empty reply")
    candidates = [cleaned]
    match = _JSON_BLOCK.search(cleaned)
    if match:
        candidates.append(match.group(1))
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start : end + 1])
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise AIError("model reply did not contain a JSON object")


class OpenRouterClient:
    def __init__(self, settings: AISettings, client: object | None = None) -> None:
        if not settings.api_key:
            raise AIError("OPENROUTER_API_KEY is not set")
        if not settings.model:
            raise AIError("OPENROUTER_MODEL is not set")
        self.settings = settings
        self._injected_client = client

    def _client(self):
        if self._injected_client is not None:
            return self._injected_client
        try:
            from openai import OpenAI
        except ModuleNotFoundError as exc:  # pragma: no cover - dependency guard
            raise AIError(
                "the openai package is not installed. Run: pip install -r requirements-ai.txt"
            ) from exc
        return OpenAI(
            api_key=self.settings.api_key,
            base_url=self.settings.base_url,
            timeout=self.settings.timeout,
            max_retries=1,
            default_headers={
                "HTTP-Referer": "https://github.com/T-HITESH-CHOW/RECONX",
                "X-Title": "RECONX",
            },
        )

    def test_connection(self) -> dict:
        client = self._client()
        try:
            models = client.models.list()
        except Exception as exc:  # noqa: BLE001 - reported to the operator
            raise AIError(f"OpenRouter connection failed: {redact_text(str(exc))}") from exc
        ids = [getattr(item, "id", "") for item in getattr(models, "data", [])]
        return {
            "ok": True,
            "model_available": self.settings.model in ids if ids else None,
            "model": self.settings.model,
            "models_seen": len(ids),
        }

    def analyze(self, system_prompt: str, user_prompt: str) -> tuple[Analysis, dict]:
        client = self._client()
        try:
            response = client.chat.completions.create(
                model=self.settings.model,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=self.settings.max_tokens,
                response_format={"type": "json_object"},
            )
        except Exception as exc:  # noqa: BLE001
            raise AIError(f"OpenRouter request failed: {redact_text(str(exc))}") from exc

        content = ""
        if response.choices:
            content = response.choices[0].message.content or ""
        payload = extract_json(content)
        try:
            analysis = Analysis.model_validate(payload)
        except Exception as exc:  # noqa: BLE001
            raise AIError(
                f"model output failed schema validation: {redact_text(str(exc))}"
            ) from exc

        usage: dict = {}
        if getattr(response, "usage", None) is not None:
            usage = {
                "prompt_tokens": getattr(response.usage, "prompt_tokens", None),
                "completion_tokens": getattr(response.usage, "completion_tokens", None),
                "total_tokens": getattr(response.usage, "total_tokens", None),
            }
        return analysis, usage
