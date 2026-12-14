"""Read-only projections of persisted scan state for the local dashboard.

Every value here comes from the database. Nothing is simulated, and no
credential is ever included.
"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from reconx.core.enums import ApprovalStatus, ScanStatus
from reconx.database import repositories as repo

MAX_GRAPH_NODES = 1500


def _json(raw: str | None) -> Any:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def _stamp(value: datetime | None) -> str | None:
    return value.isoformat(timespec="seconds") + "Z" if value else None


def stamp(value: datetime | None) -> str | None:
    """Public timestamp formatter for the dashboard server."""
    return _stamp(value)


def json_value(raw: str | None) -> Any:
    """Public JSON reader for the dashboard server."""
    return _json(raw)


def scan_summary(database_url: str, scan: Any) -> dict:
    counts = repo.scan_counts(database_url, scan.id)
    findings = repo.list_findings(database_url, scan.id)
    by_severity: dict[str, int] = {}
    for finding in findings:
        by_severity[finding.severity] = by_severity.get(finding.severity, 0) + 1
    tools = [
        {
            "adapter": execution.adapter,
            "stage": execution.stage,
            "status": execution.status,
            "error": execution.error,
            "started_at": _stamp(execution.started_at),
            "finished_at": _stamp(execution.finished_at),
            "duration": _duration(execution.started_at, execution.finished_at),
            "attempts": len(repo.list_attempts(database_url, execution.id)),
        }
        for execution in repo.list_executions(database_url, scan.id)
    ]
    done = sum(1 for tool in tools if tool["status"] in {"completed", "skipped"})
    failed = sum(1 for tool in tools if tool["status"] in {"failed", "timed_out", "cancelled"})
    scope = _json(scan.scope_json)
    return {
        "scope": {
            "includes": scope.get("includes") or [],
            "excludes": scope.get("excludes") or [],
            "allow_private": bool(scope.get("allow_private")),
        },
        "id": scan.id,
        "target": scan.target,
        "target_type": scan.target_type,
        "status": scan.status,
        "authorization": scan.authorization_note,
        "created_at": _stamp(scan.created_at),
        "started_at": _stamp(scan.started_at),
        "finished_at": _stamp(scan.finished_at),
        "duration": _duration(scan.started_at, scan.finished_at),
        "counts": counts,
        "findings_by_severity": by_severity,
        "tools": tools,
        "progress": {
            "tools_total": len(tools),
            "tools_done": done,
            "tools_failed": failed,
            "percent": round(100 * done / len(tools)) if tools else 0,
        },
        "approvals": [
            {
                "id": approval.id,
                "kind": approval.kind,
                "title": approval.title,
                "status": approval.status,
                "proposal": _json(approval.proposal_json),
                "requested_at": _stamp(approval.requested_at),
            }
            for approval in repo.list_approvals(database_url, scan.id)
        ],
        "reports": [
            {
                "kind": artifact.kind,
                "path": artifact.path,
                "bytes": artifact.bytes,
                "mime": artifact.mime,
            }
            for artifact in repo.list_artifacts(database_url, scan.id)
            if artifact.kind == "report"
        ],
        "artifacts": [
            {
                "kind": artifact.kind,
                "path": artifact.path,
                "bytes": artifact.bytes,
                "sha256": artifact.sha256,
                "mime": artifact.mime,
            }
            for artifact in repo.list_artifacts(database_url, scan.id)
        ],
    }


def _duration(start: datetime | None, end: datetime | None) -> float | None:
    if start is None:
        return None
    finish = end or datetime.utcnow()
    return round(max((finish - start).total_seconds(), 0.0), 2)


def surface_graph(database_url: str, scan_id: str, include_findings: bool = True) -> dict:
    scan = repo.get_scan(database_url, scan_id)
    if scan is None:
        return {"nodes": [], "edges": []}
    nodes: dict[str, dict] = {}
    edges: dict[tuple[str, str, str], dict] = {}

    def add_node(node_id: str, label: str, kind: str, **extra: Any) -> None:
        if node_id in nodes or len(nodes) >= MAX_GRAPH_NODES:
            return
        nodes[node_id] = {"id": node_id, "label": label, "kind": kind, **extra}

    def add_edge(src: str, dst: str, relation: str) -> None:
        if src in nodes and dst in nodes:
            edges[(src, dst, relation)] = {"source": src, "target": dst, "relation": relation}

    root = f"scan:{scan.id}"
    add_node(
        root,
        scan.target,
        "target",
        status=scan.status,
        data={"target_type": scan.target_type},
    )

    assets = repo.list_assets(database_url, scan_id)
    for asset in assets:
        add_node(
            f"asset:{asset.id}",
            asset.value,
            asset.kind,
            source=asset.source,
            first_seen=_stamp(asset.first_seen),
            data=_json(asset.data_json),
        )
    by_value = {asset.value: f"asset:{asset.id}" for asset in assets}

    for asset in assets:
        node_id = f"asset:{asset.id}"
        if node_id not in nodes:
            continue
        if asset.kind in {"subdomain", "ip", "domain"}:
            add_edge(root, node_id, "contains")
    for relation in repo.list_relations(database_url, scan_id):
        add_edge(f"asset:{relation.src_id}", f"asset:{relation.dst_id}", relation.relation)

    for endpoint in repo.list_endpoints(database_url, scan_id):
        node_id = f"endpoint:{endpoint.id}"
        add_node(
            node_id,
            endpoint.url,
            "endpoint",
            source=endpoint.source,
            first_seen=_stamp(endpoint.first_seen),
            status_code=endpoint.status_code,
            data=_json(endpoint.data_json),
        )
        host = endpoint.url.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
        add_edge(by_value.get(host, root), node_id, "has_endpoint")

    if include_findings:
        for finding in repo.list_findings(database_url, scan_id):
            node_id = f"finding:{finding.id}"
            add_node(
                node_id,
                finding.title,
                "finding",
                source=finding.source,
                target=finding.target,
                severity=finding.severity,
                status=finding.status,
                data=_json(finding.evidence_json),
            )
            host = finding.target.split("//", 1)[-1].split("/", 1)[0].split(":")[0]
            add_edge(by_value.get(host, root), node_id, "has_finding")

    return {"nodes": list(nodes.values()), "edges": list(edges.values())}


def execution_graph(database_url: str, scan_id: str) -> dict:
    executions = {
        execution.id: execution for execution in repo.list_executions(database_url, scan_id)
    }
    assets_by_source: dict[str, int] = {}
    for asset in repo.list_assets(database_url, scan_id):
        assets_by_source[asset.source] = assets_by_source.get(asset.source, 0) + 1
    endpoints_by_source: dict[str, int] = {}
    for endpoint in repo.list_endpoints(database_url, scan_id):
        endpoints_by_source[endpoint.source] = endpoints_by_source.get(endpoint.source, 0) + 1
    findings_by_source: dict[str, int] = {}
    for finding in repo.list_findings(database_url, scan_id):
        findings_by_source[finding.source] = findings_by_source.get(finding.source, 0) + 1

    nodes = []
    for node in repo.list_workflow_nodes(database_url, scan_id):
        execution = executions.get(node.execution_id or "")
        command = _json(execution.command_json) if execution else []
        metrics = _json(execution.metrics_json) if execution else {}
        adapter = execution.adapter if execution else node.label
        attempts = repo.list_attempts(database_url, execution.id) if execution is not None else []
        exit_codes = [attempt.exit_code for attempt in attempts if attempt.exit_code is not None]
        nodes.append(
            {
                "id": node.id,
                "label": node.label,
                "kind": node.kind,
                "status": node.status,
                "execution_id": node.execution_id,
                "depends_on": _json(node.depends_on_json) or [],
                "adapter": adapter,
                "stage": execution.stage if execution else None,
                "target": execution.target if execution else None,
                "command": command if isinstance(command, list) else [],
                "started_at": _stamp(execution.started_at) if execution else None,
                "finished_at": _stamp(execution.finished_at) if execution else None,
                "duration": _duration(execution.started_at, execution.finished_at)
                if execution
                else None,
                "exit_code": exit_codes[-1] if exit_codes else None,
                "attempts": len(attempts),
                "error": execution.error if execution else None,
                "metrics": metrics if isinstance(metrics, dict) else {},
                "results": {
                    "assets": assets_by_source.get(adapter, 0),
                    "endpoints": endpoints_by_source.get(adapter, 0),
                    "findings": findings_by_source.get(adapter, 0),
                },
            }
        )
    present = {node["id"] for node in nodes}
    edges = [
        {"source": edge.src, "target": edge.dst, "relation": "depends_on"}
        for edge in repo.list_workflow_edges(database_url, scan_id)
        if edge.src in present and edge.dst in present
    ]
    return {"nodes": nodes, "edges": edges}


def scan_comparison(database_url: str, scan_id: str) -> dict:
    """Compare one scan with the previous completed scan of the same target.

    Only stored rows are compared. A difference is not a vulnerability.
    """
    scan = repo.get_scan(database_url, scan_id)
    if scan is None:
        return {"available": False, "reason": "scan not found"}
    previous = None
    for candidate in repo.list_scans(database_url, limit=200):
        if (
            candidate.id != scan.id
            and candidate.target == scan.target
            and candidate.status == "completed"
            and candidate.created_at < scan.created_at
        ):
            previous = candidate
            break
    if previous is None:
        return {
            "available": False,
            "reason": "no earlier completed scan of this target",
            "current": {"id": scan.id, "target": scan.target},
        }

    def assets(scan_ref) -> dict[str, str]:
        return {
            f"{asset.kind}:{asset.value}": asset.value
            for asset in repo.list_assets(database_url, scan_ref.id)
        }

    def endpoints(scan_ref) -> set[str]:
        return {endpoint.url for endpoint in repo.list_endpoints(database_url, scan_ref.id)}

    def findings(scan_ref) -> dict[str, str]:
        return {
            f"{finding.title}|{finding.target}": finding.severity
            for finding in repo.list_findings(database_url, scan_ref.id)
        }

    def technologies(scan_ref) -> set[str]:
        return {
            asset.value
            for asset in repo.list_assets(database_url, scan_ref.id)
            if asset.kind == "technology"
        }

    current_assets, previous_assets = assets(scan), assets(previous)
    current_endpoints, previous_endpoints = endpoints(scan), endpoints(previous)
    current_findings, previous_findings = findings(scan), findings(previous)
    current_tech, previous_tech = technologies(scan), technologies(previous)

    return {
        "available": True,
        "current": {"id": scan.id, "target": scan.target, "created_at": _stamp(scan.created_at)},
        "previous": {
            "id": previous.id,
            "target": previous.target,
            "created_at": _stamp(previous.created_at),
        },
        "assets": {
            "added": sorted(set(current_assets) - set(previous_assets)),
            "removed": sorted(set(previous_assets) - set(current_assets)),
        },
        "endpoints": {
            "added": sorted(current_endpoints - previous_endpoints),
            "removed": sorted(previous_endpoints - current_endpoints),
        },
        "findings": {
            "added": sorted(set(current_findings) - set(previous_findings)),
            "resolved": sorted(set(previous_findings) - set(current_findings)),
        },
        "technologies": {
            "added": sorted(current_tech - previous_tech),
            "removed": sorted(previous_tech - current_tech),
        },
        "note": "Differences come from stored scan rows. They are not vulnerability claims.",
    }


def events(database_url: str, scan_id: str, after: int = 0, limit: int = 300) -> dict:
    rows = repo.list_events(database_url, scan_id, limit=limit)
    items = [
        {
            "seq": event.seq,
            "type": event.type,
            "ts": _stamp(event.ts),
            "execution_id": event.execution_id,
            "payload": _json(event.payload_json),
        }
        for event in rows
        if event.seq > after
    ]
    items.sort(key=lambda item: item["seq"])
    return {"events": items, "last_seq": max((item["seq"] for item in items), default=after)}


def ai_status() -> dict:
    """Truthful AI state for the header. Never includes the key."""
    try:
        from reconx.ai.config import load_ai_settings

        settings = load_ai_settings()
    except Exception:  # noqa: BLE001 - the dashboard must still load
        return {"enabled": False, "configured": False, "model": None}
    return {
        "enabled": bool(settings.enabled),
        "configured": bool(settings.configured),
        "model": settings.model or None,
    }


def ai_analysis(database_url: str, scan_id: str) -> dict | None:
    """The latest stored AI analysis for a scan, or None when there is none."""
    from pathlib import Path

    artifacts = [
        artifact
        for artifact in repo.list_artifacts(database_url, scan_id)
        if artifact.kind == "ai_analysis"
    ]
    if not artifacts:
        return None
    artifact = artifacts[-1]
    path = Path(artifact.path)
    if not path.is_file():
        return {"available": False, "file": path.name}
    try:
        payload = _json(path.read_text(encoding="utf-8", errors="replace"))
    except OSError:
        return {"available": False, "file": path.name}
    if not isinstance(payload, dict):
        return {"available": False, "file": path.name}
    analysis = payload.get("analysis") or {}
    return {
        "available": True,
        "file": path.name,
        "model": payload.get("model"),
        "usage": payload.get("usage") or {},
        "followup": bool(payload.get("followup")),
        "evidence": payload.get("evidence") or {},
        "grounding": payload.get("grounding") or [],
        "summary": analysis.get("summary") or "",
        "observations": (analysis.get("observations") or [])[:20],
        "gaps": (analysis.get("gaps") or [])[:20],
        "tool_failures": (analysis.get("tool_failures") or [])[:20],
        "next_steps": (analysis.get("next_steps") or [])[:20],
        "proposals": (analysis.get("proposals") or [])[:8],
    }


def snapshot(database_url: str, scan_id: str) -> dict:
    scan = repo.get_scan(database_url, scan_id)
    if scan is None:
        raise KeyError(scan_id)
    return {
        "ai": {**ai_status(), "analysis": ai_analysis(database_url, scan_id)},
        "scan": scan_summary(database_url, scan),
        "surface": surface_graph(database_url, scan_id),
        "execution": execution_graph(database_url, scan_id),
        "events": events(database_url, scan_id)["events"],
    }


def light_summary(database_url: str, scan_id: str) -> dict:
    """Small payload for the live stream: status, counts and pending approvals."""
    scan = repo.get_scan(database_url, scan_id)
    if scan is None:
        return {"status": None, "counts": {}, "pending": 0}
    return {
        "status": scan.status,
        "counts": repo.scan_counts(database_url, scan_id),
        "pending": pending_count(database_url, scan_id),
    }


def latest_scan_id(database_url: str) -> str | None:
    scans = repo.list_scans(database_url, limit=1)
    return scans[0].id if scans else None


def pending_count(database_url: str, scan_id: str) -> int:
    return len(repo.list_approvals(database_url, scan_id, ApprovalStatus.PENDING))


def scan_ids(database_url: str, limit: int = 50) -> list[str]:
    return [scan.id for scan in repo.list_scans(database_url, limit=limit)]


def status_of(database_url: str, scan_id: str) -> str | None:
    scan = repo.get_scan(database_url, scan_id)
    return scan.status if scan else None


ACTIVE_STATUSES = {ScanStatus.RUNNING, ScanStatus.AWAITING_APPROVAL, ScanStatus.PAUSED}
