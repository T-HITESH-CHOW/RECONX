"""Burp Suite Professional REST API client.

Documented API surface used here (Burp Professional, REST API enabled in
Settings → Suite → REST API):

    GET  /{api_key}/v0.1/            service information
    POST /{api_key}/v0.1/scan        start a scan
    GET  /{api_key}/v0.1/scan/{id}   scan status and issues

Limitations (real, not simulated):
  * The Burp REST API exists only in Burp Suite Professional.
  * Burp must be running locally with the API enabled and a key configured.
  * RECONX does not modify Burp configuration or install extensions.
  * A live Burp instance was not available while this code was written, so
    only the request/response handling is covered by automated tests.
"""

from __future__ import annotations

import json

import httpx

from reconx.utils.logging import get_logger
from reconx.utils.redact import redact_text

log = get_logger(__name__)


class BurpError(Exception):
    pass


class BurpClient:
    def __init__(
        self,
        base_url: str = "http://127.0.0.1:1337",
        api_key: str = "",
        timeout: float = 10.0,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout

    @property
    def configured(self) -> bool:
        return bool(self.api_key)

    def _url(self, path: str) -> str:
        if not self.api_key:
            raise BurpError("BURP_API_KEY is not set")
        return f"{self.base_url}/{self.api_key}/v0.1/{path.lstrip('/')}"

    def health(self) -> dict:
        if not self.api_key:
            return {"ok": False, "detail": "BURP_API_KEY is not set (Professional only)"}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(self._url(""))
        except httpx.HTTPError as exc:
            return {"ok": False, "detail": redact_text(str(exc))}
        if response.status_code >= 400:
            return {"ok": False, "detail": f"HTTP {response.status_code}"}
        detail = "connected"
        try:
            payload = response.json()
            version = payload.get("burp_version") or payload.get("version")
            if version:
                detail = f"connected, Burp {version}"
        except json.JSONDecodeError:
            pass
        return {"ok": True, "detail": detail}

    def start_scan(self, urls: list[str], scope: list[str] | None = None) -> dict:
        if not urls:
            raise BurpError("no URLs to scan")
        body = {
            "urls": urls,
            "scope": {"include": scope or []},
        }
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post(self._url("scan"), json=body)
        except httpx.HTTPError as exc:
            raise BurpError(f"request failed: {redact_text(str(exc))}") from exc
        if response.status_code >= 400:
            raise BurpError(f"Burp returned HTTP {response.status_code}: {response.text[:200]}")
        try:
            return response.json()
        except json.JSONDecodeError as exc:
            raise BurpError("Burp returned a non-JSON reply") from exc

    def scan_status(self, task_id: str) -> dict:
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.get(self._url(f"scan/{task_id}"))
        except httpx.HTTPError as exc:
            raise BurpError(f"request failed: {redact_text(str(exc))}") from exc
        if response.status_code >= 400:
            raise BurpError(f"Burp returned HTTP {response.status_code}")
        return response.json()

    def scope_config(self, include: list[str], exclude: list[str]) -> dict:
        """A portable description of the scope for manual import."""
        return {
            "target": {"scope": {"advanced_mode": True}},
            "include": [{"enabled": True, "host": item} for item in include],
            "exclude": [{"enabled": True, "host": item} for item in exclude],
        }
