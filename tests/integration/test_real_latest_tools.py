"""Opt-in live integration test against a local HTTP lab.

Set RECONX_LIVE_TOOLS=1 to run it. This test executes the installed external
binaries, so it is excluded from normal and CI test runs.
"""

from __future__ import annotations

import asyncio
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from reconx.ai.config import AISettings
from reconx.core.enums import ScanStatus
from reconx.core.orchestrator import Orchestrator
from reconx.core.runner import Runner
from reconx.database import repositories as repo
from reconx.database.session import init_db
from reconx.scope.models import Scope
from reconx.tools.registry import ToolRegistry, ToolSettings

pytestmark = pytest.mark.skipif(
    os.environ.get("RECONX_LIVE_TOOLS") != "1",
    reason="set RECONX_LIVE_TOOLS=1 to execute installed external tools",
)

PAGES = {
    "/": (
        b"<html><title>RECONX live lab</title><body>RECONX-LIVE "
        b"<a href='/admin'>admin</a><a href='/login'>login</a>"
        b"<script src='/js/app.js'></script></body></html>"
    ),
    "/admin": b"<html><title>Admin</title><body>RECONX-LIVE</body></html>",
    "/login": b"<html><title>Login</title><body>login</body></html>",
    "/js/app.js": b"fetch('/api/hidden');",
    "/api/hidden": b'{"ok":true}',
}


class LabHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        body = PAGES.get(self.path.split("?")[0], b"not found")
        self.send_response(200 if self.path.split("?")[0] in PAGES else 404)
        self.send_header(
            "Content-Type",
            "application/json" if self.path == "/api/hidden" else "text/html",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def lab():
    server = ThreadingHTTPServer(("127.0.0.1", 0), LabHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


def test_latest_tools_against_local_lab(settings, lab):
    init_db(settings.database_url)
    registry = ToolRegistry(
        Runner(),
        {"waymore": ToolSettings({"enabled": False})},
    )
    for name in ("httpx", "katana", "gowitness"):
        info = asyncio.run(registry.probe(name))
        assert info.available, name
        assert info.compatibility == "compatible", (name, info.version)

    scope = Scope.from_rules(["127.0.0.1"], allow_private=True)
    scan = repo.create_scan(
        settings.database_url,
        target=lab,
        target_type="url",
        scope=scope.to_dict(),
        authorization_note="local lab",
    )
    orchestrator = Orchestrator(
        settings,
        scan.id,
        registry=registry,
        ai_settings=AISettings(enabled=False),
    )
    final = asyncio.run(orchestrator.run())
    assert final == ScanStatus.COMPLETED

    endpoints = {endpoint.url for endpoint in repo.list_endpoints(settings.database_url, scan.id)}
    assert lab in endpoints
    assert f"{lab}/admin" in endpoints

    assets = repo.list_assets(settings.database_url, scan.id)
    screenshots = [
        asset
        for asset in assets
        if asset.kind == "service" and '"screenshot"' in (asset.data_json or "")
    ]
    assert screenshots, "gowitness screenshot was not persisted"

    executions = repo.list_executions(settings.database_url, scan.id)
    by_name = {execution.adapter: execution for execution in executions}
    for name in ("httpx", "katana", "gowitness"):
        assert by_name[name].status == "completed", (name, by_name[name].status)
        assert repo.list_attempts(settings.database_url, by_name[name].id)
