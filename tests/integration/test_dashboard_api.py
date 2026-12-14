"""Tests for the local dashboard server."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from reconx.core.enums import ScanStatus
from reconx.dashboard.server import create_app
from reconx.database import repositories as repo
from reconx.database.session import init_db
from reconx.scope.models import Scope


@pytest.fixture()
def seeded(tmp_path):
    url = f"sqlite:///{tmp_path / 'reconx.db'}"
    init_db(url)
    scope = Scope.from_rules(["example.com"], allow_private=True)
    scan = repo.create_scan(url, target="example.com", target_type="domain", scope=scope.to_dict())
    assets = {}
    for kind, value in (
        ("domain", "example.com"),
        ("subdomain", "www.example.com"),
        ("ip", "203.0.113.10"),
    ):
        assets[value] = repo.upsert_asset(url, scan.id, kind=kind, value=value, source="subfinder")
    repo.add_relation(
        url, scan.id, assets["www.example.com"].id, assets["203.0.113.10"].id, "resolves_to"
    )
    repo.upsert_endpoint(
        url,
        scan.id,
        endpoint_url="https://www.example.com/admin",
        method="GET",
        status_code=403,
        content_type="text/html",
        source="ffuf",
    )
    return url, scan


@pytest.fixture()
def client(seeded):
    url, scan = seeded
    app = create_app(url, scan.id, token="test-token", workspace=None)
    with TestClient(app, base_url="http://127.0.0.1:8765") as test_client:
        yield test_client, url, scan


def test_index_injects_the_token(client):
    test_client, _, _ = client
    response = test_client.get("/")
    assert response.status_code == 200
    assert "test-token" in response.text
    assert "RECONX" in response.text


def test_health_reports_a_stable_instance_id(client):
    test_client, url, _ = client
    first = test_client.get("/api/health").json()
    second = test_client.get("/api/health").json()
    assert first["instance"] == second["instance"]
    from reconx.dashboard.server import instance_id

    assert first["instance"] == instance_id(url)


def test_non_local_host_is_rejected(seeded):
    url, scan = seeded
    app = create_app(url, scan.id, token="t")
    with TestClient(app, base_url="http://example.test") as remote:
        assert remote.get("/api/health").status_code == 403


def test_scan_list_and_detail(client):
    test_client, _, scan = client
    listing = test_client.get("/api/scans").json()
    assert [item["id"] for item in listing["scans"]] == [scan.id]
    detail = test_client.get(f"/api/scans/{scan.id}").json()
    assert detail["target"] == "example.com"
    assert detail["counts"]["assets"] == 3
    assert detail["counts"]["endpoints"] == 1


def test_snapshot_has_graph_backed_by_rows(client):
    test_client, _, scan = client
    snapshot = test_client.get(f"/api/scans/{scan.id}/snapshot").json()
    kinds = {node["kind"] for node in snapshot["surface"]["nodes"]}
    assert {"target", "subdomain", "ip", "endpoint"} <= kinds
    labels = {node["label"] for node in snapshot["surface"]["nodes"]}
    assert "www.example.com" in labels
    assert "https://www.example.com/admin" in labels
    assert snapshot["events"] == []
    assert snapshot["scan"]["id"] == scan.id


def test_snapshot_includes_the_ai_analysis(seeded, tmp_path):
    url, scan = seeded
    payload = {
        "model": "vendor/model",
        "usage": {"total_tokens": 12},
        "evidence": {"sha256": "a" * 64},
        "analysis": {
            "summary": "Two hosts are live.",
            "observations": ["nginx on www"],
            "gaps": [],
            "tool_failures": [],
            "next_steps": [],
            "proposals": [
                {
                    "tool": "katana",
                    "target": "https://www.example.com",
                    "reason": "crawl",
                    "evidence": ["asset:1"],
                    "expected_outcome": "stored endpoints",
                    "risk": "active",
                    "approval_required": True,
                    "options": {},
                }
            ],
        },
    }
    path = tmp_path / "ai-analysis.json"
    path.write_text(json.dumps(payload), encoding="utf-8")
    repo.add_artifact(
        url,
        scan.id,
        execution_id=None,
        kind="ai_analysis",
        path=str(path),
        sha256="b" * 64,
        size=path.stat().st_size,
        mime="application/json",
    )
    app = create_app(url, scan.id, token="t")
    with TestClient(app, base_url="http://127.0.0.1:8765") as local:
        snapshot = local.get(f"/api/scans/{scan.id}/snapshot").json()
    analysis = snapshot["ai"]["analysis"]
    assert analysis["available"] is True
    assert analysis["summary"] == "Two hosts are live."
    assert analysis["proposals"][0]["tool"] == "katana"
    assert analysis["model"] == "vendor/model"


def test_graph_filters_findings(client):
    test_client, _, scan = client
    graph = test_client.get(f"/api/scans/{scan.id}/graph?findings=false").json()
    assert all(node["kind"] != "finding" for node in graph["nodes"])


def test_events_are_ordered_and_incremental(client):
    test_client, url, scan = client
    from reconx.core.enums import EventType
    from reconx.core.events import Emitter

    emitter = Emitter(url, scan.id)
    emitter.emit(EventType.SCAN_STARTED)
    emitter.emit(EventType.ASSET_DISCOVERED, value="www.example.com")
    payload = test_client.get(f"/api/scans/{scan.id}/events").json()
    seqs = [event["seq"] for event in payload["events"]]
    assert seqs == sorted(seqs)
    assert [event["type"] for event in payload["events"]] == ["SCAN_STARTED", "ASSET_DISCOVERED"]
    latest = test_client.get(f"/api/scans/{scan.id}/events?after={seqs[-1]}").json()
    assert latest["events"] == []


def test_control_needs_token_and_changes_status(client):
    test_client, url, scan = client
    assert (
        test_client.post(f"/api/scans/{scan.id}/control", json={"action": "pause"}).status_code
        == 403
    )
    response = test_client.post(
        f"/api/scans/{scan.id}/control",
        json={"action": "pause"},
        headers={"x-reconx-token": "test-token"},
    )
    assert response.status_code == 200
    assert repo.get_scan(url, scan.id).status == ScanStatus.PAUSED


def test_approval_decision_is_persisted(client):
    test_client, url, scan = client
    approval = repo.create_approval(
        url, scan.id, kind="intense_tool", title="Run nuclei", proposal={"tool": "nuclei"}
    )
    response = test_client.post(
        f"/api/approvals/{approval.id}",
        json={"decision": "approve"},
        headers={"x-reconx-token": "test-token"},
    )
    assert response.status_code == 200
    assert repo.get_approval(url, approval.id).status == "approved"
    again = test_client.post(
        f"/api/approvals/{approval.id}",
        json={"decision": "approve"},
        headers={"x-reconx-token": "test-token"},
    )
    assert again.status_code == 409


def test_websocket_sends_snapshot(client):
    test_client, url, scan = client
    with test_client.websocket_connect(f"/ws/{scan.id}") as socket:
        message = json.loads(socket.receive_text())
        assert message["type"] == "snapshot"
        assert message["scan"]["id"] == scan.id
        assert message["surface"]["nodes"]


def test_websocket_rejects_unknown_scan(client):
    test_client, _, _ = client
    with pytest.raises(WebSocketDisconnect):
        with test_client.websocket_connect("/ws/scan_missing") as socket:
            socket.receive_text()


def test_report_endpoint_stays_inside_workspace(client):
    test_client, _, scan = client
    assert test_client.get(f"/api/reports/{scan.id}/0").status_code == 404


def test_snapshot_exposes_artifacts_and_reports_only(seeded, tmp_path):
    url, scan = seeded
    workspace = tmp_path / "ws"
    report = workspace / "reports" / "scan.md"
    report.parent.mkdir(parents=True)
    report.write_text("# report\n", encoding="utf-8")
    repo.add_artifact(
        url,
        scan.id,
        execution_id=None,
        kind="report",
        path=str(report),
        sha256="0" * 64,
        size=report.stat().st_size,
        mime="text/markdown",
    )
    stdout = workspace / "stdout.out"
    stdout.write_text("raw tool output\n", encoding="utf-8")
    repo.add_artifact(
        url,
        scan.id,
        execution_id=None,
        kind="stdout",
        path=str(stdout),
        sha256="1" * 64,
        size=stdout.stat().st_size,
        mime="text/plain",
    )
    app = create_app(url, scan.id, token="t", workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1:8765") as local:
        snapshot = local.get(f"/api/scans/{scan.id}/snapshot").json()
        assert len(snapshot["scan"]["artifacts"]) == 2
        assert len(snapshot["scan"]["reports"]) == 1
        body = local.get(f"/api/reports/{scan.id}/0").json()
        assert body["text"] == "# report\n"


def test_dashboard_serves_the_2d_pipeline_assets(seeded):
    url, scan = seeded
    app = create_app(url, scan.id, token="t")
    with TestClient(app, base_url="http://127.0.0.1:8765") as local:
        page = local.get("/")
        app_js = local.get("/static/app.js")
        script = local.get("/static/pipeline.js")
        old_three = local.get("/static/three.module.min.js")
    assert page.status_code == 200
    assert 'id="pipeline"' in page.text
    assert 'id="pipeline-minimap"' in page.text
    assert 'id="surface"' in page.text
    assert "graph3d" not in page.text
    assert app_js.status_code == 200
    assert "./pipeline.js" in app_js.text
    assert script.status_code == 200
    assert "class Pipeline" in script.text
    assert old_three.status_code == 404


def test_current_scan_prefers_an_active_scan(seeded):
    url, scan = seeded
    repo.set_scan_status(url, scan.id, ScanStatus.RUNNING)
    newer = repo.create_scan(
        url, "other.example.com", "domain", {"includes": ["other.example.com"]}
    )
    repo.set_scan_status(url, newer.id, ScanStatus.COMPLETED)
    from reconx.dashboard.server import scan_of

    assert scan_of(url, None) == scan.id


def test_scan_comparison_uses_stored_rows(tmp_path):
    url = f"sqlite:///{tmp_path / 'compare.db'}"
    init_db(url)
    scope = Scope.from_rules(["example.com"])
    previous = repo.create_scan(url, "example.com", "domain", scope.to_dict())
    repo.upsert_asset(url, previous.id, "subdomain", "old.example.com", source="demo")
    repo.set_scan_status(url, previous.id, ScanStatus.COMPLETED)
    current = repo.create_scan(url, "example.com", "domain", scope.to_dict())
    repo.upsert_asset(url, current.id, "subdomain", "new.example.com", source="demo")
    repo.upsert_endpoint(
        url,
        current.id,
        endpoint_url="https://new.example.com/login",
        method="GET",
        status_code=200,
        content_type="text/html",
        source="demo",
    )
    repo.set_scan_status(url, current.id, ScanStatus.COMPLETED)
    app = create_app(url, current.id, token="t")
    with TestClient(app, base_url="http://127.0.0.1:8765") as local:
        result = local.get(f"/api/scans/{current.id}/comparison").json()
    assert result["available"] is True
    assert "subdomain:new.example.com" in result["assets"]["added"]
    assert "subdomain:old.example.com" in result["assets"]["removed"]
    assert "https://new.example.com/login" in result["endpoints"]["added"]


def test_execution_detail_exposes_real_attempt_output(seeded, tmp_path):
    url, scan = seeded
    workspace = tmp_path / "ws"
    stdout = workspace / "stdout.log"
    stdout.parent.mkdir(parents=True)
    stdout.write_text("subfinder result\n", encoding="utf-8")
    execution = repo.create_execution(
        url, scan.id, "subfinder", "example.com", "subdomain", ["subfinder", "-d", "example.com"]
    )
    attempt = repo.create_attempt(url, execution.id, 1, 60)
    repo.finish_attempt(
        url,
        attempt.id,
        status="completed",
        exit_code=0,
        stdout_path=str(stdout),
        stderr_path=None,
        command_path=None,
        output_bytes=18,
        output_lines=1,
        truncated=False,
    )
    app = create_app(url, scan.id, token="t", workspace=workspace)
    with TestClient(app, base_url="http://127.0.0.1:8765") as local:
        detail = local.get(f"/api/scans/{scan.id}/executions/{execution.id}").json()
    assert detail["adapter"] == "subfinder"
    assert detail["command"] == ["subfinder", "-d", "example.com"]
    assert detail["attempts"][0]["exit_code"] == 0
    assert detail["attempts"][0]["stdout"] == "subfinder result\n"
