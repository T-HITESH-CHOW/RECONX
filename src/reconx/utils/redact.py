"""Secret redaction.

Every log record, diagnostic message and stored event passes through here.
"""

from __future__ import annotations

import re

MASK = "***REDACTED***"

_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    # OpenRouter / OpenAI style keys
    (re.compile(r"\bsk-or-v1-[A-Za-z0-9_\-]{8,}"), MASK),
    (re.compile(r"\bsk-[A-Za-z0-9_\-]{16,}"), MASK),
    # Bearer tokens and Authorization headers
    (re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._\-]{8,}"), f"Bearer {MASK}"),
    (re.compile(r"(?i)(authorization\s*[:=]\s*)(\S+)"), rf"\1{MASK}"),
    # key=value / key: value forms
    (
        re.compile(
            r"(?i)\b([A-Za-z0-9_\-]*(?:api[_\-]?key|apikey|token|secret|password|passwd|credential)[A-Za-z0-9_\-]*)"
            r"(\s*[:=]\s*)(['\"]?)([^\s'\"]{3,})\3"
        ),
        rf"\1\2\3{MASK}\3",
    ),
)

# Keys whose values must never be shown, used by config display helpers.
SENSITIVE_KEYS = frozenset(
    {
        "api_key",
        "apikey",
        "openrouter_api_key",
        "token",
        "secret",
        "password",
        "authorization",
        "cookie",
        "set-cookie",
    }
)


def redact_text(value: str) -> str:
    """Replace secret-looking substrings in ``value``."""
    if not value:
        return value
    result = value
    for pattern, replacement in _PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def is_sensitive_key(key: str) -> bool:
    lowered = key.lower().replace("-", "_")
    return lowered in SENSITIVE_KEYS or any(
        part in lowered for part in ("api_key", "secret", "token")
    )


def mask_secret(value: str) -> str:
    """Show only a short suffix of a secret, never the whole value."""
    if not value:
        return ""
    if len(value) <= 8:
        return MASK
    return f"{value[:3]}...{value[-4:]}"
