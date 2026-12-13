"""OpenRouter client (OpenAI-compatible API).

The client validates every reply against the schema. It retries a bounded
number of times: a transport blip or a malformed reply gets one repair round
with a stricter instruction. Authentication and model errors are never
retried, because another identical request cannot fix them.
"""

from __future__ import annotations

import json
import re
import time

from reconx.ai.config import AISettings
from reconx.ai.schemas import Analysis
from reconx.core.errors import ReconxError
from reconx.utils.logging import get_logger
from reconx.utils.redact import redact_text

log = get_logger(__name__)

_JSON_BLOCK = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)
_TRAILING_COMMA = re.compile(r",\s*([}\]])")
_NO_RETRY_MARKERS = (
    "401",
    "403",
    "api key",
    "unauthorized",
    "model not found",
    "no endpoints found",
    "is not a valid model",
)

REPAIR_INSTRUCTION = (
    "Your previous reply was not valid JSON for the required schema. "
    "Reply again with one JSON object only. No prose, no code fences, no comments. "
    "Keys: summary, observations, gaps, tool_failures, next_steps, proposals. "
    "Each proposal: tool, target, reason, risk, options. "
    "Use only the tools subfinder, dnsx, httpx, waymore, katana, gowitness, ffuf, nuclei."
)


class AIError(ReconxError):
    pass


def _repair(text: str) -> str:
    """Safe repairs: strip a BOM and trailing commas. Never invents data."""
    cleaned = text.replace("\ufeff", "").strip()
    cleaned = _TRAILING_COMMA.sub(r"\1", cleaned)
    return cleaned


def _is_free(pricing: object) -> bool | None:
    """True when the provider lists zero cost, None when pricing is not listed."""
    if pricing is None:
        return None

    def value(name: str) -> float | None:
        raw = pricing.get(name) if isinstance(pricing, dict) else getattr(pricing, name, None)
        try:
            return float(raw)
        except (TypeError, ValueError):
            return None

    prices = [value("prompt"), value("completion"), value("request")]
    known = [price for price in prices if price is not None]
    if not known:
        return None
    return all(price == 0 for price in known)


def _backoff(attempt: int) -> None:
    """Short bounded wait before a retry. attempt is 1-based."""
    time.sleep(min(0.5 * (2 ** (attempt - 1)), 4.0))


def extract_json(text: str) -> dict:
    """Pull a JSON object out of a model reply."""
    cleaned = text.strip()
    if not cleaned:
        raise AIError("model returned an empty reply")
    candidates = [cleaned, _repair(cleaned)]
    match = _JSON_BLOCK.search(cleaned)
    if match:
        candidates.append(match.group(1))
        candidates.append(_repair(match.group(1)))
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        snippet = cleaned[start : end + 1]
        candidates.append(snippet)
        candidates.append(_repair(snippet))
    for candidate in candidates:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return value
    raise AIError("model reply did not contain a JSON object")


def _retryable(error: AIError) -> bool:
    message = str(error).lower()
    return not any(marker in message for marker in _NO_RETRY_MARKERS)


class OpenRouterClient:
    def __init__(self, settings: AISettings, client: object | None = None) -> None:
        if not settings.api_key:
            raise AIError("OPENROUTER_API_KEY is not set")
        if not settings.model:
            raise AIError("OPENROUTER_MODEL is not set")
        self.settings = settings
        self._injected_client = client
        self.attempts = 0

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
        entries = list(getattr(models, "data", []) or [])
        ids = [getattr(item, "id", "") for item in entries]
        free = None
        for item in entries:
            if getattr(item, "id", "") == self.settings.model:
                free = _is_free(getattr(item, "pricing", None))
                break
        return {
            "ok": True,
            "model_available": self.settings.model in ids if ids else None,
            "model": self.settings.model,
            "models_seen": len(ids),
            "free": free,
        }

    def analyze(self, system_prompt: str, user_prompt: str) -> tuple[Analysis, dict]:
        attempts = max(1, int(self.settings.max_attempts or 1))
        last_error: AIError | None = None
        self.attempts = 0
        for attempt in range(1, attempts + 1):
            self.attempts = attempt
            prompt = user_prompt
            if attempt > 1:
                prompt = f"{user_prompt}\n\n{REPAIR_INSTRUCTION}"
            try:
                analysis, usage = self._analyze_once(system_prompt, prompt)
            except AIError as exc:
                last_error = exc
                if not _retryable(exc):
                    raise
                if attempt >= attempts:
                    raise AIError(f"AI request failed after {attempts} attempts: {exc}") from exc
                log.warning("AI attempt %s failed, retrying: %s", attempt, exc)
                _backoff(attempt)
                continue
            usage = {**usage, "attempts": attempt}
            return analysis, usage
        assert last_error is not None
        raise AIError(f"AI request failed after {attempts} attempts: {last_error}")

    def _analyze_once(self, system_prompt: str, user_prompt: str) -> tuple[Analysis, dict]:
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
