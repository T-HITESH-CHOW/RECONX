from __future__ import annotations

import json

import respx
from httpx import Response

from reconx.database import repositories as repo
from reconx.integrations.burp.client import BurpClient, BurpError
from reconx.integrations.caido.client import CaidoClient
from reconx.integrations.export import export_urls


def test_burp_requires_key():
    result = BurpClient().health()
    assert result["ok"] is False
    assert "BURP_API_KEY" in result["detail"]


@respx.mock
def test_burp_health_ok():
    respx.get("http://127.0.0.1:1337/abc/v0.1/").mock(
        return_value=Response(200, json={"burp_version": "2024.1"})
    )
    result = BurpClient("http://127.0.0.1:1337", "abc").health()
    assert result["ok"] is True
    assert "2024.1" in result["detail"]


@respx.mock
def test_burp_start_scan_posts_scope():
    route = respx.post("http://127.0.0.1:1337/abc/v0.1/scan").mock(
        return_value=Response(200, json={"task_id": "1"})
    )
    result = BurpClient("http://127.0.0.1:1337", "abc").start_scan(
        ["https://example.com"], ["example.com"]
    )
    assert result["task_id"] == "1"
    body = json.loads(route.calls[0].request.content)
    assert body["urls"] == ["https://example.com"]


@respx.mock
def test_burp_error_status():
    respx.post("http://127.0.0.1:1337/abc/v0.1/scan").mock(return_value=Response(403))
    try:
        BurpClient("http://127.0.0.1:1337", "abc").start_scan(["https://example.com"])
    except BurpError as exc:
        assert "403" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected BurpError")


def test_caido_requires_token():
    result = CaidoClient().health()
    assert result["ok"] is False
    assert "CAIDO_TOKEN" in result["detail"]


@respx.mock
def test_caido_health_ok():
    respx.post("http://127.0.0.1:8080/graphql").mock(
        return_value=Response(200, json={"data": {"__typename": "Query"}})
    )
    result = CaidoClient("http://127.0.0.1:8080", "token").health()
    assert result["ok"] is True


def test_export_urls(settings):
    scan = repo.create_scan(
        settings.database_url, "example.com", "domain", {"includes": ["example.com"]}
    )
    repo.upsert_endpoint(settings.database_url, scan.id, "https://example.com/login")
    outputs = export_urls(settings, scan.id, "both")
    names = {path.name for path in outputs}
    assert any("burp-urls" in name for name in names)
    assert any("caido-sitemap" in name for name in names)
    sitemap = next(path for path in outputs if "caido-sitemap" in path.name)
    data = json.loads(sitemap.read_text())
    assert "https://example.com/login" in data["urls"]
