"""End-to-end scan tests with fake tool binaries. No network access."""

from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

import pytest

from reconx.ai.config import AISettings
from reconx.ai.schemas import Analysis, ProposedAction
from reconx.core.enums import ApprovalKind, ApprovalStatus, EventType, ScanStatus
from reconx.core.orchestrator import Orchestrator
from reconx.core.runner import Runner
from reconx.database import repositories as repo
from reconx.graph.execution import build_execution_graph
from reconx.reporting.generator import generate_report
from reconx.scope.models import Scope
from reconx.tools.registry import ToolRegistry, ToolSettings
from reconx.visualization.render import render_execution_graph


def test_operator_url_keeps_its_scheme_and_port(settings):
    scope = Scope.from_rules(["http://127.0.0.1:9100"], allow_private=True)
    orchestrator = Orchestrator.__new__(Orchestrator)
    orchestrator.database_url = settings.database_url
    orchestrator.scan_id = "scan_test"
    targets = orchestrator._targets_for(  # noqa: SLF001
        "httpx", "127.0.0.1", scope, "http://127.0.0.1:9100"
    )
    assert targets == ["http://127.0.0.1:9100"]
    crawl = orchestrator._targets_for(  # noqa: SLF001
        "katana", "127.0.0.1", scope, "http://127.0.0.1:9100"
    )
    assert crawl == ["http://127.0.0.1:9100"]


@pytest.mark.usefixtures("fake_bin")
def test_ip_target_skips_subfinder(settings):
    scope = Scope.from_rules(["127.0.0.1"], allow_private=True)
    scan = repo.create_scan(
        settings.database_url,
        target="127.0.0.1",
        target_type="ip",
        scope=scope.to_dict(),
        authorization_note="test",
    )
    final = asyncio.run(make_orchestrator(settings, scan.id).run())
    assert final == ScanStatus.COMPLETED
    adapters = {
        execution.adapter for execution in repo.list_executions(settings.database_url, scan.id)
    }
    assert "subfinder" not in adapters
    assert "dnsx" in adapters
    types = {event.type for event in repo.list_events(settings.database_url, scan.id)}
    assert "TOOL_SKIPPED" in types


def new_scan(settings, scope: Scope):
    return repo.create_scan(
        settings.database_url,
        target="example.com",
        target_type="domain",
        scope=scope.to_dict(),
        authorization_note="test",
    )


def make_orchestrator(settings, scan_id, tool_settings=None, ai_settings=None):
    runner = Runner()
    registry = ToolRegistry(runner, tool_settings or {})
    return Orchestrator(
        settings,
        scan_id,
        registry=registry,
        ai_settings=ai_settings or AISettings(enabled=False),
    )


@pytest.mark.usefixtures("fake_bin")
def test_unsupported_tool_version_is_skipped_and_recorded(settings, tmp_path):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    old = tmp_path / "old-katana"
    old.write_text("#!/bin/sh\necho 'katana v1.0.0'\n", encoding="utf-8")
    old.chmod(0o755)
    tools = {"katana": ToolSettings({"binary": str(old)})}

    final = asyncio.run(make_orchestrator(settings, scan.id, tools).run())

    assert final == ScanStatus.COMPLETED
    adapters = {
        execution.adapter for execution in repo.list_executions(settings.database_url, scan.id)
    }
    assert "katana" not in adapters
    events = [
        repo.event_payload(event)
        for event in repo.list_events(settings.database_url, scan.id)
        if event.type == EventType.TOOL_SKIPPED
        and repo.event_payload(event).get("adapter") == "katana"
    ]
    assert events
    assert "older than minimum" in events[0]["reason"]


@pytest.mark.usefixtures("fake_bin")
def test_full_recon_chain_persists_real_results(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    orchestrator = make_orchestrator(settings, scan.id)

    final = asyncio.run(orchestrator.run())

    assert final == ScanStatus.COMPLETED
    assets = {asset.value for asset in repo.list_assets(settings.database_url, scan.id)}
    assert "www.example.com" in assets
    assert "api.example.com" in assets
    assert "93.184.216.34" in assets
    assert "out-of-scope.test" not in assets

    endpoints = [endpoint.url for endpoint in repo.list_endpoints(settings.database_url, scan.id)]
    assert "https://www.example.com/" in endpoints
    assert "https://www.example.com/login" in endpoints

    executions = repo.list_executions(settings.database_url, scan.id)
    adapters = {execution.adapter for execution in executions}
    assert {"subfinder", "dnsx", "httpx", "katana", "waymore"} <= adapters
    for execution in executions:
        attempts = repo.list_attempts(settings.database_url, execution.id)
        assert attempts, execution.adapter
        assert attempts[0].stdout_path
    assert all(execution.status == "completed" for execution in executions)

    events = repo.list_events(settings.database_url, scan.id)
    types = {event.type for event in events}
    assert {"SCAN_STARTED", "TOOL_STARTED", "TOOL_COMPLETED", "SCAN_COMPLETED"} <= types

    artifacts = repo.list_artifacts(settings.database_url, scan.id)
    assert artifacts
    assert all(len(artifact.sha256) == 64 for artifact in artifacts)


@pytest.mark.usefixtures("fake_bin")
def test_execution_graph_is_rebuilt_from_database(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    asyncio.run(make_orchestrator(settings, scan.id).run())

    graph = build_execution_graph(settings.database_url, scan.id)
    assert graph.number_of_nodes() >= 7
    assert graph.number_of_edges() >= 6
    labels = {attrs["label"] for _, attrs in graph.nodes(data=True)}
    assert {"subfinder", "dnsx", "httpx", "ai analysis"} <= labels
    rendered = render_execution_graph(graph)
    assert "subfinder" in rendered
    assert "[x]" in rendered


@pytest.mark.usefixtures("fake_bin")
def test_active_tool_requires_approval_then_runs(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    tools = {"nuclei": ToolSettings({"enabled": True})}

    first = asyncio.run(make_orchestrator(settings, scan.id, tools).run())
    assert first == ScanStatus.AWAITING_APPROVAL
    pending = repo.list_approvals(settings.database_url, scan.id, ApprovalStatus.PENDING)
    assert len(pending) == 1
    assert pending[0].kind == "intense_tool"
    assert repo.list_findings(settings.database_url, scan.id) == []

    assert repo.decide_approval(settings.database_url, pending[0].id, ApprovalStatus.APPROVED)

    second = asyncio.run(make_orchestrator(settings, scan.id, tools).run())
    assert second == ScanStatus.COMPLETED
    findings = repo.list_findings(settings.database_url, scan.id)
    assert len(findings) == 1
    assert findings[0].severity == "medium"
    assert findings[0].status == "observed"

    approval = repo.get_approval(settings.database_url, pending[0].id)
    proposal = json.loads(approval.proposal_json)
    assert proposal["executed"] is True


@pytest.mark.usefixtures("fake_bin")
def test_rejected_tool_is_skipped(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    tools = {"nuclei": ToolSettings({"enabled": True})}
    asyncio.run(make_orchestrator(settings, scan.id, tools).run())
    pending = repo.list_approvals(settings.database_url, scan.id, ApprovalStatus.PENDING)[0]
    repo.decide_approval(
        settings.database_url,
        pending[0].id if isinstance(pending, list) else pending.id,
        ApprovalStatus.REJECTED,
    )

    final = asyncio.run(make_orchestrator(settings, scan.id, tools).run())
    assert final == ScanStatus.COMPLETED
    assert repo.list_findings(settings.database_url, scan.id) == []


@pytest.mark.usefixtures("fake_bin")
def test_failure_creates_retry_approval_and_keeps_attempt(settings, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL", "1")
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    final = asyncio.run(make_orchestrator(settings, scan.id).run())
    assert final == ScanStatus.AWAITING_APPROVAL

    executions = repo.list_executions(settings.database_url, scan.id)
    failed = [execution for execution in executions if execution.status == "failed"]
    assert failed
    attempts = repo.list_attempts(settings.database_url, failed[0].id)
    assert attempts[0].status == "failed"
    assert attempts[0].error

    kinds = {approval.kind for approval in repo.list_approvals(settings.database_url, scan.id)}
    assert "retry" in kinds


@pytest.mark.usefixtures("fake_bin")
def test_cancel_prevents_start(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    repo.set_scan_status(settings.database_url, scan.id, ScanStatus.CANCELLED)
    final = asyncio.run(make_orchestrator(settings, scan.id).run())
    assert final == ScanStatus.CANCELLED


@pytest.mark.usefixtures("fake_bin")
def test_pause_is_honoured_between_stages(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    repo.set_scan_status(settings.database_url, scan.id, ScanStatus.PAUSED)

    async def scenario():
        orchestrator = make_orchestrator(settings, scan.id)
        task = asyncio.create_task(orchestrator.run())
        await asyncio.sleep(1.0)
        assert not task.done()
        repo.set_scan_status(settings.database_url, scan.id, ScanStatus.RUNNING)
        return await asyncio.wait_for(task, timeout=60)

    final = asyncio.run(scenario())
    assert final == ScanStatus.COMPLETED


def test_proposal_options_cannot_widen_scope(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    orchestrator = make_orchestrator(settings, scan.id)
    approval = SimpleNamespace(id="approval_test")
    proposal = {
        "tool": "httpx",
        "target": "http://www.example.com",
        "options": {
            "targets": ["http://evil.test", "http://www.example.com"],
            "wordlist": "/etc/passwd",
            "url": "http://evil.test",
            "severity": "high",
            "depth": 2,
        },
    }
    orchestrator._binary_names["httpx"] = "httpx-toolkit"  # noqa: SLF001
    ctx = orchestrator._context_for_proposal(approval, proposal, scope)  # noqa: SLF001
    assert ctx.binary == "httpx-toolkit"
    assert ctx.options["targets"] == ["http://www.example.com"]
    assert "wordlist" not in ctx.options
    assert "url" not in ctx.options
    assert ctx.options["severity"] == "high"
    assert ctx.options["depth"] == 2


@pytest.mark.usefixtures("fake_bin")
def test_approved_proposal_runs_and_ai_followup_sees_results(settings, monkeypatch):
    import reconx.core.orchestrator as orchestrator_module

    calls = {"n": 0}

    class FakeAIWorkflow:
        def __init__(self, ai_settings, database_url):
            self.evidence = {}

        def run(self, scan_id):
            calls["n"] += 1
            self.evidence = {
                "scan": {"counts": {"assets": 3, "endpoints": 2}},
                "asset_total": 3,
                "endpoint_total": 2,
            }
            return Analysis(summary=f"pass {calls['n']}"), {"total_tokens": 25}, None

    monkeypatch.setattr(orchestrator_module, "AIWorkflow", FakeAIWorkflow)
    monkeypatch.setattr(
        "reconx.ai.provider.ensure_free_selection",
        lambda settings: {"id": settings.model, "free": True},
    )
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    approval = repo.create_approval(
        settings.database_url,
        scan.id,
        kind=ApprovalKind.AI_PROPOSAL,
        title="AI: httpx http://www.example.com",
        proposal={
            "tool": "httpx",
            "target": "http://www.example.com",
            "options": {"targets": ["http://www.example.com"]},
            "executed": False,
        },
    )
    assert repo.decide_approval(settings.database_url, approval.id, ApprovalStatus.APPROVED)

    ai_settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    final = asyncio.run(make_orchestrator(settings, scan.id, ai_settings=ai_settings).run())
    assert final == ScanStatus.COMPLETED
    assert calls["n"] == 2

    events = repo.list_events(settings.database_url, scan.id)
    completed = [event for event in events if event.type == EventType.AI_ANALYSIS_COMPLETED]
    followups = [
        event
        for event in completed
        if json.loads(event.payload_json or "{}").get("followup") is True
    ]
    assert len(completed) == 2
    assert len(followups) == 1

    node_ids = {node.id for node in repo.list_workflow_nodes(settings.database_url, scan.id)}
    assert f"ai@{scan.id}" in node_ids
    assert f"ai:followup@{scan.id}" in node_ids

    artifacts = repo.list_artifacts(settings.database_url, scan.id)
    analysis_artifacts = [a for a in artifacts if a.kind == "ai_analysis"]
    assert len(analysis_artifacts) == 2
    first = json.loads(
        (settings.workspace.artifacts_dir / scan.id / "ai-analysis.json").read_text()
    )
    assert len(first["evidence"]["sha256"]) == 64
    assert first["evidence"]["scan_id"] == scan.id
    approval_row = repo.get_approval(settings.database_url, approval.id)
    assert json.loads(approval_row.proposal_json)["executed"] is True


@pytest.mark.usefixtures("fake_bin")
def test_ai_proposals_become_approvals_with_evidence(settings, monkeypatch):
    import reconx.core.orchestrator as orchestrator_module

    class FakeAIWorkflow:
        def __init__(self, ai_settings, database_url):
            self.evidence = {"scan": {"counts": {}}, "asset_total": 0, "endpoint_total": 0}
            self.warnings = ["AI grounding removed 1 proposal(s) with no valid evidence reference"]

        def run(self, scan_id):
            return (
                Analysis(
                    summary="One recommendation.",
                    proposals=[
                        ProposedAction(
                            tool="httpx",
                            target="http://www.example.com",
                            reason="probe the discovered service",
                            evidence=["asset:1"],
                            expected_outcome="stored HTTP metadata",
                            risk="active",
                        ),
                        ProposedAction(
                            tool="nuclei",
                            target="evil.test",
                            reason="out of scope",
                            evidence=["asset:2"],
                            expected_outcome="should be dropped",
                            risk="intrusive",
                        ),
                    ],
                ),
                {"total_tokens": 10},
                None,
            )

    monkeypatch.setattr(orchestrator_module, "AIWorkflow", FakeAIWorkflow)
    monkeypatch.setattr(
        "reconx.ai.provider.ensure_free_selection",
        lambda settings: {"id": settings.model, "free": True},
    )
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    ai_settings = AISettings(enabled=True, api_key="test-key-not-a-secret", model="vendor/model")
    final = asyncio.run(make_orchestrator(settings, scan.id, ai_settings=ai_settings).run())

    assert final == ScanStatus.AWAITING_APPROVAL
    approvals = [
        item
        for item in repo.list_approvals(settings.database_url, scan.id)
        if item.kind == ApprovalKind.AI_PROPOSAL
    ]
    assert len(approvals) == 1
    stored = json.loads(approvals[0].proposal_json)
    assert stored["target"] == "http://www.example.com"
    assert stored["evidence"] == ["asset:1"]
    assert stored["expected_outcome"] == "stored HTTP metadata"
    assert stored["approval_required"] is True
    assert stored["executed"] is False

    warnings = [
        json.loads(event.payload_json or "{}").get("warning", "")
        for event in repo.list_events(settings.database_url, scan.id)
        if event.type == EventType.TOOL_WARNING
    ]
    assert any("grounding" in warning for warning in warnings)


@pytest.mark.usefixtures("fake_bin")
def test_report_uses_stored_rows(settings):
    scope = Scope.from_rules(["example.com"])
    scan = new_scan(settings, scope)
    asyncio.run(make_orchestrator(settings, scan.id).run())
    outputs = generate_report(settings, scan.id)
    markdown = outputs["markdown"].read_text()
    assert "www.example.com" in markdown
    assert "Only rows stored in the RECONX database are reported" in markdown
    html = outputs["html"].read_text()
    assert "<table>" in html
    assert "www.example.com" in html
