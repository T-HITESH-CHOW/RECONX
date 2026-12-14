"""OpenRouter client (OpenAI-compatible API).

The client validates every reply against the schema. It retries a bounded
number of times: a transport blip, a rate limit or a malformed reply gets one
repair round with a stricter instruction. Authentication, model, context and
invalid-request errors are never retried, because another identical request
cannot fix them.
"""

from __future__ import annotations

import json
import re
import time
from typing import Any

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
    "404",
    "400",
    "api key",
    "unauthorized",
    "model not found",
    "no endpoints found",
    "is not a valid model",
    "context length",
    "context_length",
    "maximum context",
    "too many tokens",
    "too large for the model context",
    "not available to this key",
    "invalid request",
    "response_format",
)

REPAIR_INSTRUCTION = (
    "Your previous reply was not valid JSON for the required schema. "
    "Reply again with one JSON object only. No prose, no code fences, no comments. "
    "Keys: summary, observations, gaps, tool_failures, next_steps, proposals. "
    "Every observation must end with a real [asset:N], [endpoint:N], [finding:N], "
    "[execution:ID] or [scan:ID] reference from the evidence. "
    "Each proposal needs: tool, target, reason, evidence (real references), "
    "expected_outcome, risk, approval_required (true), options. "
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


def _model_id(entry: object) -> str:
    return str(getattr(entry, "id", "") or "")


def _free_alternatives(entries: list, current: str) -> list[dict]:
    alternatives = [
        {
            "id": _model_id(entry),
            "context_length": getattr(entry, "context_length", None),
        }
        for entry in entries
        if _model_id(entry).endswith(":free")
        and _model_id(entry) != current
        and _is_free(getattr(entry, "pricing", None)) is not False
    ]
    alternatives.sort(key=lambda item: item["context_length"] or 0, reverse=True)
    return alternatives[:8]


def _diagnostic(exc: Exception) -> str:
    """Turn a provider exception into a useful message without a secret."""
    message = redact_text(str(exc)).strip()
    lowered = message.lower()
    status = getattr(exc, "status_code", None)
    name = type(exc).__name__.lower()
    if status in {401, 403} or "unauthorized" in lowered or "invalid api key" in lowered:
        return "the API key was rejected. Check OPENROUTER_API_KEY."
    if status == 429 or "rate limit" in lowered or "too many requests" in lowered:
        return "the provider rate limit was reached. Wait and retry, or use another free model."
    if status == 404 or "model not found" in lowered or "no endpoints found" in lowered:
        return "the configured model is not available to this key. Run: reconx ai test"
    if any(
        marker in lowered
        for marker in ("context length", "context_length", "maximum context", "too many tokens")
    ):
        return (
            "the evidence is too large for the model context. Lower the evidence limits "
            "or choose a model with a larger context."
        )
    if "timeout" in lowered or "timed out" in lowered or "timeout" in name:
        return "the request timed out. Check the network and AI_TIMEOUT."
    if any(
        marker in lowered
        for marker in ("connection", "network", "dns", "name resolution", "ssl", "certificate")
    ):
        return "the network request failed. Check the connection and OPENROUTER_BASE_URL."
    if status == 400 or "invalid request" in lowered:
        return message or "the provider rejected the request."
    return message or type(exc).__name__


def _json_mode_unsupported(exc: Exception) -> bool:
    message = redact_text(str(exc)).lower()
    return (
        "response_format" in message or "json mode" in message or "json_schema" in message
    ) and ("support" in message or "invalid" in message or "unknown" in message)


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
            max_retries=0,
            default_headers={
                "HTTP-Referer": "https://github.com/T-HITESH-CHOW/RECONX",
                "X-Title": "RECONX",
            },
        )

    def test_connection(self) -> dict:
        """Verify the key, model access, free price and one real completion.

        The models endpoint is public on OpenRouter, so listing models does not
        prove that a key is valid. The small completion does.
        """
        client = self._client()
        try:
            models = client.models.list()
        except Exception as exc:  # noqa: BLE001 - reported to the operator
            raise AIError(f"OpenRouter model list failed: {_diagnostic(exc)}") from exc
        entries = list(getattr(models, "data", []) or [])
        ids = [_model_id(entry) for entry in entries]
        entry = next((item for item in entries if _model_id(item) == self.settings.model), None)
        if entry is not None:
            free = _is_free(getattr(entry, "pricing", None))
        else:
            free = False if ids else None
        result: dict[str, Any] = {
            "ok": True,
            "model_available": self.settings.model in ids if ids else None,
            "model": self.settings.model,
            "models_seen": len(ids),
            "free": free,
            "context_length": getattr(entry, "context_length", None) if entry else None,
            "free_alternatives": _free_alternatives(entries, self.settings.model),
            "auth_ok": None,
        }

        # A missing, paid or unpriced model must not receive a request.
        if result["model_available"] is not True or free is not True:
            return result

        started = time.perf_counter()
        try:
            response = client.chat.completions.create(
                model=self.settings.model,
                messages=[
                    {"role": "system", "content": "Reply with the word OK."},
                    {"role": "user", "content": "Connection test."},
                ],
                temperature=0,
                max_tokens=32,
            )
        except Exception as exc:  # noqa: BLE001
            raise AIError(f"OpenRouter completion test failed: {_diagnostic(exc)}") from exc
        content = ""
        if getattr(response, "choices", None):
            content = (response.choices[0].message.content or "").strip()
        if not content:
            raise AIError("the model returned an empty reply during the connection test")
        result.update(
            {
                "auth_ok": True,
                "reply": redact_text(content)[:40],
                "latency_ms": round((time.perf_counter() - started) * 1000),
            }
        )
        return result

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
        request: dict[str, Any] = {
            "model": self.settings.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0.2,
            "max_tokens": self.settings.max_tokens,
            "response_format": {"type": "json_object"},
        }
        try:
            try:
                response = client.chat.completions.create(**request)
            except Exception as exc:  # noqa: BLE001
                if not _json_mode_unsupported(exc):
                    raise
                # Some free models reject the JSON response format. The prompt
                # still requires one JSON object, so retry once without it.
                log.warning("model rejected JSON mode; retrying without response_format")
                request.pop("response_format", None)
                response = client.chat.completions.create(**request)
        except Exception as exc:  # noqa: BLE001
            raise AIError(f"OpenRouter request failed: {_diagnostic(exc)}") from exc

        content = ""
        finish_reason = None
        if getattr(response, "choices", None):
            choice = response.choices[0]
            content = choice.message.content or ""
            finish_reason = getattr(choice, "finish_reason", None)
        if not content.strip():
            if finish_reason == "length":
                raise AIError(
                    "the model used all output tokens before it returned JSON; "
                    "raise AI_MAX_TOKENS or reduce the evidence"
                )
            raise AIError("model returned an empty reply")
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
