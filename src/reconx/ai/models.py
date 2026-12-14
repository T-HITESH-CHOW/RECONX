"""OpenRouter free-model discovery, filtering and transparent ranking.

The catalogue is public. Pricing is read from the catalogue metadata, never from
the model-name suffix. A model is eligible only when both prompt and completion
prices are exactly zero and the model can return text with JSON-mode support.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

import httpx

from reconx.core.errors import ReconxError
from reconx.utils.redact import redact_text

FREE_ROUTER_ID = "openrouter/free"
FREE_ROUTER_NOTE = (
    "OpenRouter chooses the model for each request. The actual model can change, "
    "so this option is not reproducible for scan analysis. Prefer a pinned model."
)

_EXCLUDED_ID = re.compile(
    r"(embed|embedding|rerank|reranker|image-gen|text-to-image|stable-diffusion|"
    r"dall-e|flux|midjourney|lyria|music|audio|speech|tts|video|veo|sora|imagen)",
    re.IGNORECASE,
)
_SECURITY_HINTS = (
    "security",
    "cyber",
    "vulnerability",
    "penetration",
    "threat",
    "instruct",
    "reasoning",
    "agent",
)


class ModelDiscoveryError(ReconxError):
    """The catalogue could not be retrieved or understood."""


@dataclass(frozen=True)
class FreeModel:
    id: str
    name: str
    provider: str
    context_length: int
    pricing: dict[str, float]
    capabilities: tuple[str, ...]
    availability: str
    score: float
    score_parts: dict[str, float] = field(default_factory=dict)
    latency_ms: int | None = None
    notes: str = ""

    @property
    def free(self) -> bool:
        return self.pricing.get("prompt") == 0 and self.pricing.get("completion") == 0

    def public_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "provider": self.provider,
            "context_length": self.context_length,
            "pricing": self.pricing,
            "capabilities": list(self.capabilities),
            "availability": self.availability,
            "score": round(self.score, 2),
            "score_parts": {key: round(value, 2) for key, value in self.score_parts.items()},
            "latency_ms": self.latency_ms,
            "notes": self.notes,
        }


def _float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _pricing(pricing: object) -> dict[str, float] | None:
    if not isinstance(pricing, dict):
        return None
    prompt = _float(pricing.get("prompt"))
    completion = _float(pricing.get("completion"))
    request = _float(pricing.get("request"))
    if prompt is None or completion is None:
        return None
    if prompt != 0 or completion != 0:
        return None
    if request is not None and request != 0:
        return None
    return {"prompt": 0.0, "completion": 0.0, "request": request or 0.0}


def _modalities(entry: dict, key: str) -> set[str]:
    architecture = entry.get("architecture") or {}
    values = architecture.get(f"{key}_modalities")
    if isinstance(values, list):
        return {str(item).lower() for item in values}
    modality = str(architecture.get("modality") or "").lower()
    if "->" in modality:
        left, right = modality.split("->", 1)
        return {item.strip() for item in (left if key == "input" else right).split("+")}
    return set()


def _supported(entry: dict) -> set[str]:
    values = entry.get("supported_parameters") or []
    if not isinstance(values, list):
        return set()
    return {str(item).lower() for item in values}


def _context(entry: dict) -> int:
    top = entry.get("top_provider") or {}
    for value in (
        entry.get("context_length"),
        top.get("context_length"),
        (entry.get("top_provider") or {}).get("max_completion_tokens"),
    ):
        try:
            parsed = int(value)
        except (TypeError, ValueError):
            continue
        if parsed > 0:
            return parsed
    return 0


def is_eligible_entry(entry: object) -> bool:
    """Return True only for a free text chat model with JSON-mode support."""
    if not isinstance(entry, dict):
        return False
    model_id = str(entry.get("id") or "").strip()
    if not model_id or model_id == FREE_ROUTER_ID or _EXCLUDED_ID.search(model_id):
        return False
    if _pricing(entry.get("pricing")) is None:
        return False
    inputs = _modalities(entry, "input")
    outputs = _modalities(entry, "output")
    if "text" not in inputs or "text" not in outputs:
        return False
    supported = _supported(entry)
    if not ({"response_format", "structured_outputs"} & supported):
        return False
    return True


def _capabilities(entry: dict) -> tuple[str, ...]:
    supported = _supported(entry)
    can: list[str] = ["text"]
    if "response_format" in supported or "structured_outputs" in supported:
        can.append("structured_json")
    if "tools" in supported:
        can.append("tools")
    if "reasoning" in supported:
        can.append("reasoning")
    if "tool_choice" in supported:
        can.append("tool_choice")
    return tuple(can)


def _score(
    entry: dict, model_id: str, context: int, capabilities: tuple[str, ...]
) -> tuple[float, dict]:
    name = f"{entry.get('name') or ''} {entry.get('description') or ''}".lower()
    parts: dict[str, float] = {}
    parts["reasoning"] = 30.0 if "reasoning" in capabilities or "reasoning" in name else 0.0
    parts["agent_tools"] = 15.0 if "tools" in capabilities else 0.0
    # JSON mode is a filter requirement, so this score rewards the stronger
    # structured-output signal, not a model-name claim.
    parts["structured_output"] = 20.0 if "structured_outputs" in _supported(entry) else 15.0
    parts["context"] = round(min(math.log10(max(context, 1)) / math.log10(1_000_000), 1) * 20, 2)
    top = entry.get("top_provider") or {}
    limits = entry.get("per_request_limits")
    parts["reliability"] = 5.0 if top.get("is_moderated") is not None else 0.0
    parts["reliability"] += 5.0 if not limits else 0.0
    parts["cyber_suitability"] = 5.0 if any(hint in name for hint in _SECURITY_HINTS) else 0.0
    parts["latency"] = 0.0  # no reliable per-model latency in the catalogue
    return round(sum(parts.values()), 2), parts


def normalize_model(entry: dict) -> FreeModel | None:
    if not is_eligible_entry(entry):
        return None
    model_id = str(entry["id"]).strip()
    context = _context(entry)
    capabilities = _capabilities(entry)
    score, parts = _score(entry, model_id, context, capabilities)
    limits = entry.get("per_request_limits")
    top = entry.get("top_provider") or {}
    if limits:
        availability = "rate limited"
    elif top:
        availability = "available"
    else:
        availability = "provider status unavailable"
    notes = "Free pricing confirmed by catalogue metadata."
    if limits:
        notes += " Provider reports per-request limits."
    provider = model_id.split("/", 1)[0]
    name = str(entry.get("name") or model_id)
    return FreeModel(
        id=model_id,
        name=name,
        provider=provider,
        context_length=context,
        pricing=_pricing(entry.get("pricing")) or {},
        capabilities=capabilities,
        availability=availability,
        score=score,
        score_parts=parts,
        notes=notes,
    )


def rank_free_models(entries: Iterable[object]) -> list[FreeModel]:
    models = [model for entry in entries if (model := normalize_model(entry)) is not None]
    models.sort(key=lambda item: (-item.score, -item.context_length, item.id))
    return models


def select_free_model(
    entries: Iterable[object],
    *,
    exclude: set[str] | None = None,
) -> FreeModel | None:
    excluded = exclude or set()
    for model in rank_free_models(entries):
        if model.id not in excluded:
            return model
    return None


def fetch_model_catalogue(
    base_url: str = "https://openrouter.ai/api/v1",
    *,
    timeout: float = 20.0,
    transport: httpx.BaseTransport | None = None,
) -> list[dict]:
    """Fetch the public catalogue. A transport can be injected for tests."""
    url = f"{base_url.rstrip('/')}/models"
    try:
        with httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={
                "HTTP-Referer": "https://github.com/T-HITESH-CHOW/RECONX",
                "X-Title": "RECONX",
            },
        ) as client:
            response = client.get(url)
            response.raise_for_status()
            payload = response.json()
    except Exception as exc:  # noqa: BLE001 - sanitised for the operator
        message = redact_text(str(exc))[:240]
        raise ModelDiscoveryError(f"OpenRouter model catalogue failed: {message}") from exc
    data = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(data, list):
        raise ModelDiscoveryError("OpenRouter model catalogue did not contain a model list")
    return [entry for entry in data if isinstance(entry, dict)]


def model_by_id(entries: Iterable[object], model_id: str) -> FreeModel | None:
    for entry in entries:
        if isinstance(entry, dict) and str(entry.get("id") or "") == model_id:
            return normalize_model(entry)
    return None


def is_verified_free(entries: Iterable[object], model_id: str) -> bool:
    """Revalidate current pricing and capability, not the previous state."""
    return model_by_id(entries, model_id) is not None


def router_option() -> dict[str, Any]:
    return {
        "id": FREE_ROUTER_ID,
        "name": "OpenRouter free router",
        "provider": "openrouter",
        "note": FREE_ROUTER_NOTE,
    }
