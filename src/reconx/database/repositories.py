"""Data access helpers.

All database reads and writes go through this module so the rest of the code
does not depend on SQLAlchemy details.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime
from typing import Any

from sqlalchemy import func, select

from reconx.core.enums import (
    ApprovalStatus,
    AttemptStatus,
    ExecutionStatus,
    ScanStatus,
)
from reconx.database.models import (
    Approval,
    Artifact,
    Asset,
    AssetRelation,
    Endpoint,
    Execution,
    ExecutionAttempt,
    ExecutionEvent,
    Finding,
    Scan,
    WorkflowEdge,
    WorkflowNode,
    new_id,
    utcnow,
)
from reconx.database.session import session_scope


def _dumps(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, default=str)


def _loads(raw: str | None) -> Any:
    if not raw:
        return {}
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return {}


def fingerprint(*parts: str) -> str:
    digest = hashlib.sha256("\x1f".join(parts).encode("utf-8", "replace")).hexdigest()
    return digest[:40]


# --------------------------------------------------------------------------- scans


def create_scan(
    url: str,
    target: str,
    target_type: str,
    scope: dict,
    options: dict | None = None,
    authorization_note: str = "",
) -> Scan:
    scan = Scan(
        id=new_id("scan"),
        target=target,
        target_type=target_type,
        scope_json=_dumps(scope),
        options_json=_dumps(options or {}),
        authorization_note=authorization_note,
        status=ScanStatus.INITIALIZED,
    )
    with session_scope(url) as session:
        session.add(scan)
    return scan


def get_scan(url: str, scan_id: str) -> Scan | None:
    with session_scope(url) as session:
        return session.get(Scan, scan_id)


def find_scan(url: str, prefix: str) -> Scan | None:
    """Find a scan by full id or unique suffix."""
    with session_scope(url) as session:
        scan = session.get(Scan, prefix)
        if scan is not None:
            return scan
        rows = session.scalars(select(Scan).where(Scan.id.like(f"%{prefix}%"))).all()
        return rows[0] if len(rows) == 1 else None


def list_scans(url: str, limit: int = 50) -> list[Scan]:
    with session_scope(url) as session:
        return list(session.scalars(select(Scan).order_by(Scan.created_at.desc()).limit(limit)))


def current_scan(url: str) -> Scan | None:
    """The scan an operator expects next: newest active, else newest overall.

    Scan ids stay internal. Interfaces use this to restore context after a restart.
    """
    scans = list_scans(url, limit=100)
    active = {"running", "paused", "awaiting_approval"}
    for scan in scans:
        if scan.status in active:
            return scan
    return scans[0] if scans else None


def latest_completed_scan(url: str) -> Scan | None:
    """The newest completed scan, used by report without an id."""
    for scan in list_scans(url, limit=100):
        if scan.status == "completed":
            return scan
    return None


def set_scan_status(
    url: str,
    scan_id: str,
    status: ScanStatus | str,
    *,
    started: bool = False,
    finished: bool = False,
) -> None:
    with session_scope(url) as session:
        scan = session.get(Scan, scan_id)
        if scan is None:
            return
        scan.status = str(status)
        if started and scan.started_at is None:
            scan.started_at = utcnow()
        if finished:
            scan.finished_at = utcnow()


def get_scan_status(url: str, scan_id: str) -> str | None:
    with session_scope(url) as session:
        return session.scalar(select(Scan.status).where(Scan.id == scan_id))


# ---------------------------------------------------------------------- executions


def create_execution(
    url: str,
    scan_id: str,
    adapter: str,
    target: str,
    stage: str,
    argv: list[str],
) -> Execution:
    execution = Execution(
        id=new_id("exec"),
        scan_id=scan_id,
        adapter=adapter,
        stage=stage,
        target=target,
        status=ExecutionStatus.PENDING,
        command_json=_dumps(argv),
    )
    with session_scope(url) as session:
        session.add(execution)
    return execution


def get_execution(url: str, execution_id: str) -> Execution | None:
    with session_scope(url) as session:
        return session.get(Execution, execution_id)


def list_executions(url: str, scan_id: str) -> list[Execution]:
    with session_scope(url) as session:
        return list(
            session.scalars(
                select(Execution)
                .where(Execution.scan_id == scan_id)
                .order_by(Execution.created_at.asc(), Execution.id.asc())
            )
        )


def update_execution(
    url: str,
    execution_id: str,
    *,
    status: ExecutionStatus | str | None = None,
    error: str | None = None,
    metrics: dict | None = None,
    started: bool = False,
    finished: bool = False,
    command: list[str] | None = None,
) -> None:
    with session_scope(url) as session:
        execution = session.get(Execution, execution_id)
        if execution is None:
            return
        if status is not None:
            execution.status = str(status)
        if error is not None:
            execution.error = error
        if metrics is not None:
            execution.metrics_json = _dumps(metrics)
        if command is not None:
            execution.command_json = _dumps(command)
        if started and execution.started_at is None:
            execution.started_at = utcnow()
        if finished:
            execution.finished_at = utcnow()


def next_attempt_no(url: str, execution_id: str) -> int:
    with session_scope(url) as session:
        current = session.scalar(
            select(func.max(ExecutionAttempt.attempt_no)).where(
                ExecutionAttempt.execution_id == execution_id
            )
        )
        return int(current or 0) + 1


def create_attempt(
    url: str,
    execution_id: str,
    attempt_no: int,
    timeout_s: int,
) -> ExecutionAttempt:
    attempt = ExecutionAttempt(
        execution_id=execution_id,
        attempt_no=attempt_no,
        timeout_s=timeout_s,
        status=AttemptStatus.RUNNING,
    )
    with session_scope(url) as session:
        session.add(attempt)
        session.flush()
        attempt_id = attempt.id
    fresh = get_attempt(url, attempt_id)
    assert fresh is not None
    return fresh


def get_attempt(url: str, attempt_id: int) -> ExecutionAttempt | None:
    with session_scope(url) as session:
        return session.get(ExecutionAttempt, attempt_id)


def list_attempts(url: str, execution_id: str) -> list[ExecutionAttempt]:
    with session_scope(url) as session:
        return list(
            session.scalars(
                select(ExecutionAttempt)
                .where(ExecutionAttempt.execution_id == execution_id)
                .order_by(ExecutionAttempt.attempt_no.asc())
            )
        )


def finish_attempt(
    url: str,
    attempt_id: int,
    *,
    status: AttemptStatus | str,
    exit_code: int | None,
    stdout_path: str | None,
    stderr_path: str | None,
    command_path: str | None,
    output_bytes: int,
    output_lines: int,
    truncated: bool,
    error: str | None = None,
) -> None:
    with session_scope(url) as session:
        attempt = session.get(ExecutionAttempt, attempt_id)
        if attempt is None:
            return
        attempt.status = str(status)
        attempt.exit_code = exit_code
        attempt.stdout_path = stdout_path
        attempt.stderr_path = stderr_path
        attempt.command_path = command_path
        attempt.output_bytes = output_bytes
        attempt.output_lines = output_lines
        attempt.truncated = truncated
        attempt.error = error
        attempt.finished_at = utcnow()


# -------------------------------------------------------------------------- events


def append_event(
    url: str,
    scan_id: str,
    event_type: str,
    *,
    payload: dict | None = None,
    execution_id: str | None = None,
    attempt_id: int | None = None,
) -> ExecutionEvent:
    with session_scope(url) as session:
        last = session.scalar(
            select(func.max(ExecutionEvent.seq)).where(ExecutionEvent.scan_id == scan_id)
        )
        event = ExecutionEvent(
            scan_id=scan_id,
            execution_id=execution_id,
            attempt_id=attempt_id,
            seq=int(last or 0) + 1,
            ts=utcnow(),
            type=event_type,
            payload_json=_dumps(payload or {}),
        )
        session.add(event)
        session.flush()
        # Detach a plain copy so callers can read it after the session closes.
        session.expunge(event)
        return event


def list_events(
    url: str, scan_id: str, limit: int = 500, after_seq: int = 0
) -> list[ExecutionEvent]:
    with session_scope(url) as session:
        return list(
            session.scalars(
                select(ExecutionEvent)
                .where(ExecutionEvent.scan_id == scan_id, ExecutionEvent.seq > after_seq)
                .order_by(ExecutionEvent.seq.asc())
                .limit(limit)
            )
        )


def event_payload(event: ExecutionEvent) -> dict:
    return _loads(event.payload_json)


# -------------------------------------------------------------------------- assets


def upsert_asset(
    url: str,
    scan_id: str,
    kind: str,
    value: str,
    *,
    data: dict | None = None,
    source: str = "",
) -> Asset:
    now = utcnow()
    with session_scope(url) as session:
        asset = session.scalar(
            select(Asset).where(Asset.scan_id == scan_id, Asset.kind == kind, Asset.value == value)
        )
        if asset is None:
            asset = Asset(
                scan_id=scan_id,
                kind=kind,
                value=value,
                data_json=_dumps(data or {}),
                source=source,
                first_seen=now,
                last_seen=now,
            )
            session.add(asset)
        else:
            asset.last_seen = now
            if data:
                merged = {**_loads(asset.data_json), **data}
                asset.data_json = _dumps(merged)
        session.flush()
        session.expunge(asset)
        return asset


def get_asset(url: str, scan_id: str, kind: str, value: str) -> Asset | None:
    with session_scope(url) as session:
        return session.scalar(
            select(Asset).where(Asset.scan_id == scan_id, Asset.kind == kind, Asset.value == value)
        )


def find_asset_by_value(url: str, scan_id: str, value: str) -> Asset | None:
    with session_scope(url) as session:
        return session.scalar(select(Asset).where(Asset.scan_id == scan_id, Asset.value == value))


def find_endpoint(
    url: str, scan_id: str, endpoint_url: str, method: str = "GET"
) -> Endpoint | None:
    fp = fingerprint(method.upper(), endpoint_url)
    with session_scope(url) as session:
        return session.scalar(
            select(Endpoint).where(Endpoint.scan_id == scan_id, Endpoint.fingerprint == fp)
        )


def list_assets(url: str, scan_id: str, kind: str | None = None) -> list[Asset]:
    with session_scope(url) as session:
        stmt = select(Asset).where(Asset.scan_id == scan_id)
        if kind:
            stmt = stmt.where(Asset.kind == kind)
        return list(session.scalars(stmt.order_by(Asset.kind.asc(), Asset.value.asc())))


def add_relation(url: str, scan_id: str, src_id: int, dst_id: int, relation: str) -> None:
    if src_id == dst_id:
        return
    with session_scope(url) as session:
        existing = session.scalar(
            select(AssetRelation).where(
                AssetRelation.scan_id == scan_id,
                AssetRelation.src_id == src_id,
                AssetRelation.dst_id == dst_id,
                AssetRelation.relation == relation,
            )
        )
        if existing is None:
            session.add(
                AssetRelation(scan_id=scan_id, src_id=src_id, dst_id=dst_id, relation=relation)
            )


def list_relations(url: str, scan_id: str) -> list[AssetRelation]:
    with session_scope(url) as session:
        return list(session.scalars(select(AssetRelation).where(AssetRelation.scan_id == scan_id)))


# ----------------------------------------------------------------------- endpoints


def upsert_endpoint(
    url: str,
    scan_id: str,
    endpoint_url: str,
    *,
    method: str = "GET",
    status_code: int | None = None,
    content_type: str | None = None,
    source: str = "",
    data: dict | None = None,
    asset_id: int | None = None,
) -> Endpoint:
    fp = fingerprint(method.upper(), endpoint_url)
    with session_scope(url) as session:
        endpoint = session.scalar(
            select(Endpoint).where(Endpoint.scan_id == scan_id, Endpoint.fingerprint == fp)
        )
        if endpoint is None:
            endpoint = Endpoint(
                scan_id=scan_id,
                asset_id=asset_id,
                url=endpoint_url[:2048],
                method=method.upper(),
                status_code=status_code,
                content_type=(content_type or "")[:128] or None,
                fingerprint=fp,
                source=source,
                data_json=_dumps(data or {}),
            )
            session.add(endpoint)
        else:
            if status_code is not None:
                endpoint.status_code = status_code
            if content_type:
                endpoint.content_type = content_type[:128]
            if data:
                endpoint.data_json = _dumps({**_loads(endpoint.data_json), **data})
        session.flush()
        session.expunge(endpoint)
        return endpoint


def list_endpoints(url: str, scan_id: str, limit: int = 500) -> list[Endpoint]:
    with session_scope(url) as session:
        return list(
            session.scalars(
                select(Endpoint)
                .where(Endpoint.scan_id == scan_id)
                .order_by(Endpoint.id.asc())
                .limit(limit)
            )
        )


# ------------------------------------------------------------------------ findings


def upsert_finding(
    url: str,
    scan_id: str,
    *,
    source: str,
    title: str,
    target: str,
    severity: str = "info",
    evidence: dict | None = None,
    status: str = "observed",
) -> Finding:
    fp = fingerprint(source, title, target)
    now = utcnow()
    with session_scope(url) as session:
        finding = session.scalar(
            select(Finding).where(Finding.scan_id == scan_id, Finding.fingerprint == fp)
        )
        if finding is None:
            finding = Finding(
                scan_id=scan_id,
                source=source,
                fingerprint=fp,
                severity=severity,
                title=title,
                target=target,
                status=status,
                evidence_json=_dumps(evidence or {}),
                created_at=now,
                updated_at=now,
            )
            session.add(finding)
        else:
            finding.severity = severity
            finding.updated_at = now
            if evidence:
                finding.evidence_json = _dumps(_loads(finding.evidence_json) | evidence)
        session.flush()
        session.expunge(finding)
        return finding


def list_findings(url: str, scan_id: str) -> list[Finding]:
    with session_scope(url) as session:
        return list(
            session.scalars(
                select(Finding).where(Finding.scan_id == scan_id).order_by(Finding.id.asc())
            )
        )


def set_finding_status(url: str, scan_id: str, finding_id: int, status: str) -> bool:
    with session_scope(url) as session:
        finding = session.get(Finding, finding_id)
        if finding is None or finding.scan_id != scan_id:
            return False
        finding.status = status
        finding.updated_at = utcnow()
        return True


# ----------------------------------------------------------------------- approvals


def create_approval(
    url: str,
    scan_id: str,
    *,
    kind: str,
    title: str,
    proposal: dict,
) -> Approval:
    approval = Approval(
        id=new_id("approval"),
        scan_id=scan_id,
        kind=kind,
        title=title,
        proposal_json=_dumps(proposal),
        status=ApprovalStatus.PENDING,
    )
    with session_scope(url) as session:
        session.add(approval)
    return approval


def get_approval(url: str, approval_id: str) -> Approval | None:
    with session_scope(url) as session:
        return session.get(Approval, approval_id)


def list_approvals(url: str, scan_id: str, status: str | None = None) -> list[Approval]:
    with session_scope(url) as session:
        stmt = select(Approval).where(Approval.scan_id == scan_id)
        if status:
            stmt = stmt.where(Approval.status == status)
        return list(session.scalars(stmt.order_by(Approval.requested_at.asc())))


def update_approval_proposal(url: str, approval_id: str, proposal: dict) -> None:
    with session_scope(url) as session:
        approval = session.get(Approval, approval_id)
        if approval is not None:
            approval.proposal_json = _dumps(proposal)


def decide_approval(
    url: str,
    approval_id: str,
    status: ApprovalStatus | str,
    *,
    note: str | None = None,
    decided_by: str = "operator",
    proposal: dict | None = None,
) -> bool:
    with session_scope(url) as session:
        approval = session.get(Approval, approval_id)
        if approval is None or approval.status != ApprovalStatus.PENDING:
            return False
        approval.status = str(status)
        approval.decided_at = utcnow()
        approval.decided_by = decided_by
        approval.note = note
        if proposal is not None:
            approval.proposal_json = _dumps(proposal)
        return True


# ------------------------------------------------------------------ workflow graph


def upsert_workflow_node(
    url: str,
    scan_id: str,
    node_id: str,
    *,
    label: str,
    kind: str = "tool",
    status: str = "pending",
    execution_id: str | None = None,
    depends_on: list[str] | None = None,
) -> None:
    with session_scope(url) as session:
        node = session.get(WorkflowNode, node_id)
        if node is None:
            node = WorkflowNode(
                id=node_id,
                scan_id=scan_id,
                label=label,
                kind=kind,
                status=status,
                execution_id=execution_id,
                depends_on_json=_dumps(depends_on or []),
            )
            session.add(node)
        else:
            node.label = label
            node.status = status
            if execution_id is not None:
                node.execution_id = execution_id
            if depends_on is not None:
                node.depends_on_json = _dumps(depends_on)
            node.updated_at = utcnow()


def set_workflow_status(url: str, node_id: str, status: str) -> None:
    with session_scope(url) as session:
        node = session.get(WorkflowNode, node_id)
        if node is not None:
            node.status = status
            node.updated_at = utcnow()


def add_workflow_edge(url: str, scan_id: str, src: str, dst: str) -> None:
    with session_scope(url) as session:
        existing = session.scalar(
            select(WorkflowEdge).where(
                WorkflowEdge.scan_id == scan_id, WorkflowEdge.src == src, WorkflowEdge.dst == dst
            )
        )
        if existing is None:
            session.add(WorkflowEdge(scan_id=scan_id, src=src, dst=dst))


def list_workflow_nodes(url: str, scan_id: str) -> list[WorkflowNode]:
    with session_scope(url) as session:
        return list(
            session.scalars(
                select(WorkflowNode)
                .where(WorkflowNode.scan_id == scan_id)
                .order_by(WorkflowNode.created_at.asc(), WorkflowNode.id.asc())
            )
        )


def list_workflow_edges(url: str, scan_id: str) -> list[WorkflowEdge]:
    with session_scope(url) as session:
        return list(session.scalars(select(WorkflowEdge).where(WorkflowEdge.scan_id == scan_id)))


# ----------------------------------------------------------------------- artifacts


def add_artifact(
    url: str,
    scan_id: str,
    *,
    execution_id: str | None,
    kind: str,
    path: str,
    sha256: str,
    size: int,
    mime: str = "application/octet-stream",
) -> Artifact:
    artifact = Artifact(
        scan_id=scan_id,
        execution_id=execution_id,
        kind=kind,
        path=path,
        sha256=sha256,
        bytes=size,
        mime=mime,
    )
    with session_scope(url) as session:
        session.add(artifact)
        session.flush()
        session.expunge(artifact)
    return artifact


def list_artifacts(url: str, scan_id: str) -> list[Artifact]:
    with session_scope(url) as session:
        return list(
            session.scalars(
                select(Artifact).where(Artifact.scan_id == scan_id).order_by(Artifact.id.asc())
            )
        )


def scan_counts(url: str, scan_id: str) -> dict[str, int]:
    with session_scope(url) as session:
        return {
            "assets": int(
                session.scalar(select(func.count(Asset.id)).where(Asset.scan_id == scan_id)) or 0
            ),
            "endpoints": int(
                session.scalar(select(func.count(Endpoint.id)).where(Endpoint.scan_id == scan_id))
                or 0
            ),
            "findings": int(
                session.scalar(select(func.count(Finding.id)).where(Finding.scan_id == scan_id))
                or 0
            ),
            "executions": int(
                session.scalar(select(func.count(Execution.id)).where(Execution.scan_id == scan_id))
                or 0
            ),
            "events": int(
                session.scalar(
                    select(func.count(ExecutionEvent.id)).where(ExecutionEvent.scan_id == scan_id)
                )
                or 0
            ),
            "approvals_pending": int(
                session.scalar(
                    select(func.count(Approval.id)).where(
                        Approval.scan_id == scan_id, Approval.status == ApprovalStatus.PENDING
                    )
                )
                or 0
            ),
        }


def get_finding(url: str, finding_id: int) -> Finding | None:
    with session_scope(url) as session:
        return session.get(Finding, finding_id)


def latest_event_time(url: str, scan_id: str) -> datetime | None:
    with session_scope(url) as session:
        return session.scalar(
            select(func.max(ExecutionEvent.ts)).where(ExecutionEvent.scan_id == scan_id)
        )
