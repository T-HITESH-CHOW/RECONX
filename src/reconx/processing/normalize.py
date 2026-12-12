"""Normalization helpers shared by adapters and the orchestrator."""

from __future__ import annotations

import re
from urllib.parse import urlsplit, urlunsplit

from reconx.scope.models import extract_host

_HOST_RE = re.compile(r"^(?=.{1,253}$)(?!-)[a-z0-9\-_]{1,63}(?:\.(?!-)[a-z0-9\-_]{1,63})*$")
_IP_RE = re.compile(r"^[0-9a-fA-F:.]+$")


def normalize_host(value: str) -> str | None:
    host = extract_host(value)
    if not host:
        return None
    if len(host) > 253:
        return None
    if _IP_RE.match(host):
        return host
    if not _HOST_RE.match(host):
        return None
    if "." not in host:
        return None
    return host


def normalize_url(value: str) -> str | None:
    candidate = value.strip()
    if not candidate:
        return None
    if candidate.startswith("//"):
        candidate = "https:" + candidate
    if "://" not in candidate:
        candidate = "https://" + candidate
    try:
        parts = urlsplit(candidate)
    except ValueError:
        return None
    if parts.scheme not in {"http", "https"}:
        return None
    host = normalize_host(parts.hostname or "")
    if not host:
        return None
    netloc = host
    if parts.port:
        netloc = f"{host}:{parts.port}"
    return urlunsplit((parts.scheme, netloc, parts.path or "/", parts.query, ""))


def dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(items))
