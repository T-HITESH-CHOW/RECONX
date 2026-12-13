"""Report generation from persisted evidence."""

from __future__ import annotations

import hashlib
import html
import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from reconx.config.settings import Settings
from reconx.database import repositories as repo
from reconx.database.models import utcnow

COVERAGE_NOTE = (
    "Findings are observations from automated tools. They are not confirmed "
    "vulnerabilities until an operator reviews the evidence. A missing tool, a "
    "timeout or a failed stage means the related coverage was not achieved."
)


@dataclass
class ReportData:
    scan: dict = field(default_factory=dict)
    counts: dict = field(default_factory=dict)
    executions: list[dict] = field(default_factory=list)
    assets: list[dict] = field(default_factory=list)
    endpoints: list[dict] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)
    approvals: list[dict] = field(default_factory=list)
    artifacts: list[dict] = field(default_factory=list)
    events: list[dict] = field(default_factory=list)


def _fmt(value) -> str:
    if value is None:
        return "-"
    if isinstance(value, datetime):
        return value.strftime("%Y-%m-%d %H:%M:%SZ")
    return str(value)


def collect_report_data(database_url: str, scan_id: str) -> ReportData:
    scan = repo.get_scan(database_url, scan_id)
    if scan is None:
        raise ValueError(f"Scan not found: {scan_id}")
    data = ReportData()
    data.scan = {
        "id": scan.id,
        "target": scan.target,
        "type": scan.target_type,
        "status": scan.status,
        "authorization_note": scan.authorization_note,
        "created_at": scan.created_at,
        "started_at": scan.started_at,
        "finished_at": scan.finished_at,
        "scope": json.loads(scan.scope_json or "{}"),
    }
    data.counts = repo.scan_counts(database_url, scan_id)
    for execution in repo.list_executions(database_url, scan_id):
        attempts = repo.list_attempts(database_url, execution.id)
        data.executions.append(
            {
                "id": execution.id,
                "adapter": execution.adapter,
                "target": execution.target,
                "status": execution.status,
                "error": execution.error,
                "metrics": json.loads(execution.metrics_json or "{}"),
                "started_at": execution.started_at,
                "finished_at": execution.finished_at,
                "attempts": [
                    {
                        "no": attempt.attempt_no,
                        "status": attempt.status,
                        "exit_code": attempt.exit_code,
                        "error": attempt.error,
                        "truncated": attempt.truncated,
                        "stdout_path": attempt.stdout_path,
                        "bytes": attempt.output_bytes,
                        "lines": attempt.output_lines,
                    }
                    for attempt in attempts
                ],
            }
        )
    for asset in repo.list_assets(database_url, scan_id):
        data.assets.append(
            {
                "kind": asset.kind,
                "value": asset.value,
                "source": asset.source,
                "first_seen": asset.first_seen,
            }
        )
    for endpoint in repo.list_endpoints(database_url, scan_id, limit=2000):
        data.endpoints.append(
            {
                "url": endpoint.url,
                "method": endpoint.method,
                "status": endpoint.status_code,
                "content_type": endpoint.content_type,
                "source": endpoint.source,
            }
        )
    for finding in repo.list_findings(database_url, scan_id):
        data.findings.append(
            {
                "title": finding.title,
                "severity": finding.severity,
                "target": finding.target,
                "source": finding.source,
                "status": finding.status,
                "evidence": json.loads(finding.evidence_json or "{}"),
            }
        )
    for approval in repo.list_approvals(database_url, scan_id):
        data.approvals.append(
            {
                "id": approval.id,
                "kind": approval.kind,
                "title": approval.title,
                "status": approval.status,
                "decided_at": approval.decided_at,
                "note": approval.note,
            }
        )
    for artifact in repo.list_artifacts(database_url, scan_id):
        data.artifacts.append(
            {
                "kind": artifact.kind,
                "path": artifact.path,
                "sha256": artifact.sha256,
                "bytes": artifact.bytes,
            }
        )
    for event in repo.list_events(database_url, scan_id, limit=500):
        data.events.append(
            {
                "ts": event.ts,
                "type": event.type,
                "payload": json.loads(event.payload_json or "{}"),
            }
        )
    return data


def render_markdown(data: ReportData) -> str:
    scan = data.scan
    lines: list[str] = []
    lines.append(f"# RECONX report — {scan['target']}")
    lines.append("")
    lines.append(f"- Scan ID: `{scan['id']}`")
    lines.append(f"- Status: **{scan['status']}**")
    lines.append(f"- Target type: {scan['type']}")
    lines.append(f"- Created: {_fmt(scan['created_at'])}")
    lines.append(f"- Started: {_fmt(scan['started_at'])}")
    lines.append(f"- Finished: {_fmt(scan['finished_at'])}")
    if scan.get("authorization_note"):
        lines.append(f"- Authorization: {scan['authorization_note']}")
    scope = scan.get("scope") or {}
    lines.append(f"- Include: {', '.join(scope.get('includes', [])) or '-'}")
    lines.append(f"- Exclude: {', '.join(scope.get('excludes', [])) or '-'}")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    lines.append("| Metric | Count |")
    lines.append("| --- | --- |")
    for key, value in data.counts.items():
        lines.append(f"| {key} | {value} |")
    lines.append("")

    lines.append("## Executions")
    lines.append("")
    if not data.executions:
        lines.append("No executions were recorded.")
    else:
        lines.append("| Tool | Status | Target | Attempts | Duration | Error |")
        lines.append("| --- | --- | --- | --- | --- | --- |")
        for execution in data.executions:
            duration = "-"
            if execution["started_at"] and execution["finished_at"]:
                duration = (
                    f"{(execution['finished_at'] - execution['started_at']).total_seconds():.1f}s"
                )
            lines.append(
                f"| {execution['adapter']} | {execution['status']} | {execution['target']} | "
                f"{len(execution['attempts'])} | {duration} | {execution['error'] or '-'} |"
            )
            for attempt in execution["attempts"]:
                lines.append(
                    f"|  attempt {attempt['no']} | {attempt['status']} | exit={attempt['exit_code']} "
                    f"| {attempt['lines']} lines | {attempt['bytes']} bytes | "
                    f"{attempt['error'] or '-'} |"
                )
    lines.append("")

    lines.append("## Findings")
    lines.append("")
    if not data.findings:
        lines.append("No findings were reported by the executed tools.")
    else:
        for finding in data.findings:
            lines.append(
                f"- **{finding['severity'].upper()}** {finding['title']} — `{finding['target']}` "
                f"(source: {finding['source']}, status: {finding['status']})"
            )
    lines.append("")

    lines.append("## Coverage and limitations")
    lines.append("")
    lines.append(COVERAGE_NOTE)
    lines.append("")
    for execution in data.executions:
        if execution["status"] != "completed":
            reason = execution["error"] or execution["status"]
            lines.append(f"- {execution['adapter']} did not complete: {reason}")
    pending = [approval for approval in data.approvals if approval["status"] == "pending"]
    if pending:
        lines.append(
            f"- {len(pending)} approval(s) were still pending when this report was written."
        )
    lines.append("")

    lines.append("## Assets")
    lines.append("")
    if not data.assets:
        lines.append("No assets were discovered.")
    else:
        lines.append("| Kind | Value | Source | First seen |")
        lines.append("| --- | --- | --- | --- |")
        for asset in data.assets:
            lines.append(
                f"| {asset['kind']} | {asset['value']} | {asset['source']} | "
                f"{_fmt(asset['first_seen'])} |"
            )
    lines.append("")

    lines.append("## Endpoints")
    lines.append("")
    if not data.endpoints:
        lines.append("No endpoints were discovered.")
    else:
        lines.append("| Method | URL | Status | Source |")
        lines.append("| --- | --- | --- | --- |")
        for endpoint in data.endpoints:
            lines.append(
                f"| {endpoint['method']} | {endpoint['url']} | {_fmt(endpoint['status'])} | "
                f"{endpoint['source']} |"
            )
    lines.append("")

    lines.append("## Operator decisions")
    lines.append("")
    if not data.approvals:
        lines.append("No approvals were requested.")
    else:
        lines.append("| Kind | Title | Status | Decided | Note |")
        lines.append("| --- | --- | --- | --- | --- |")
        for approval in data.approvals:
            lines.append(
                f"| {approval['kind']} | {approval['title']} | {approval['status']} | "
                f"{_fmt(approval['decided_at'])} | {approval['note'] or '-'} |"
            )
    lines.append("")

    lines.append("## Evidence")
    lines.append("")
    if not data.artifacts:
        lines.append("No evidence files were written.")
    else:
        lines.append("| Kind | SHA-256 | Bytes | Path |")
        lines.append("| --- | --- | --- | --- |")
        for artifact in data.artifacts:
            lines.append(
                f"| {artifact['kind']} | `{artifact['sha256'][:16]}…` | {artifact['bytes']} | "
                f"`{artifact['path']}` |"
            )
    lines.append("")
    lines.append("---")
    lines.append(f"Generated by RECONX at {utcnow().strftime('%Y-%m-%d %H:%M:%SZ')} (UTC).")
    lines.append("Only rows stored in the RECONX database are reported.")
    return "\n".join(lines) + "\n"


def render_html(data: ReportData) -> str:
    scan = data.scan
    esc = html.escape

    def table(headers: list[str], rows: list[list[str]]) -> str:
        head = "".join(f"<th>{esc(h)}</th>" for h in headers)
        body = "".join(
            "<tr>" + "".join(f"<td>{esc(str(cell))}</td>" for cell in row) + "</tr>" for row in rows
        )
        return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"

    summary_rows = [[key, str(value)] for key, value in data.counts.items()]
    execution_rows = [
        [
            execution["adapter"],
            execution["status"],
            execution["target"],
            str(len(execution["attempts"])),
            execution["error"] or "-",
        ]
        for execution in data.executions
    ]
    asset_rows = [
        [asset["kind"], asset["value"], asset["source"], _fmt(asset["first_seen"])]
        for asset in data.assets
    ]
    endpoint_rows = [
        [endpoint["method"], endpoint["url"], _fmt(endpoint["status"]), endpoint["source"]]
        for endpoint in data.endpoints
    ]
    finding_rows = [
        [
            finding["severity"],
            finding["title"],
            finding["target"],
            finding["source"],
            finding["status"],
        ]
        for finding in data.findings
    ]
    approval_rows = [
        [approval["kind"], approval["title"], approval["status"], _fmt(approval["decided_at"])]
        for approval in data.approvals
    ]
    artifact_rows = [
        [artifact["kind"], artifact["sha256"][:16] + "…", str(artifact["bytes"]), artifact["path"]]
        for artifact in data.artifacts
    ]

    coverage_note = esc(COVERAGE_NOTE)
    coverage_items = [
        f"<li>{esc(execution['adapter'])} did not complete: {esc(execution['error'] or execution['status'])}</li>"
        for execution in data.executions
        if execution["status"] != "completed"
    ]
    pending = [approval for approval in data.approvals if approval["status"] == "pending"]
    if pending:
        coverage_items.append(
            f"<li>{len(pending)} approval(s) were still pending when this report was written.</li>"
        )
    coverage_html = f"<p>{coverage_note}</p><ul>{''.join(coverage_items)}</ul>"

    sections = [
        ("Summary", table(["Metric", "Count"], summary_rows)),
        ("Executions", table(["Tool", "Status", "Target", "Attempts", "Error"], execution_rows)),
        ("Findings", table(["Severity", "Title", "Target", "Source", "Status"], finding_rows)),
        ("Coverage and limitations", coverage_html),
        ("Assets", table(["Kind", "Value", "Source", "First seen"], asset_rows)),
        ("Endpoints", table(["Method", "URL", "Status", "Source"], endpoint_rows)),
        ("Operator decisions", table(["Kind", "Title", "Status", "Decided"], approval_rows)),
        ("Evidence", table(["Kind", "SHA-256", "Bytes", "Path"], artifact_rows)),
    ]
    body_sections = "".join(
        f"<section><h2>{esc(title)}</h2>{content or '<p>None recorded.</p>'}</section>"
        for title, content in sections
    )

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>RECONX report — {esc(scan["target"])}</title>
<style>
:root {{ color-scheme: light; }}
body {{ font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
       margin: 0; padding: 2rem; background: #fff; color: #111; line-height: 1.5; }}
header {{ border-bottom: 2px solid #111; padding-bottom: 1rem; margin-bottom: 1.5rem; }}
h1 {{ font-size: 1.4rem; margin: 0 0 .5rem; }}
h2 {{ font-size: 1rem; text-transform: uppercase; letter-spacing: .08em;
      border-bottom: 1px solid #ccc; padding-bottom: .35rem; margin-top: 2rem; }}
table {{ border-collapse: collapse; width: 100%; font-size: .82rem; margin-top: .5rem; }}
th, td {{ text-align: left; border-bottom: 1px solid #e5e5e5; padding: .35rem .5rem;
          vertical-align: top; word-break: break-word; }}
th {{ background: #f4f4f4; font-weight: 600; }}
dl {{ display: grid; grid-template-columns: max-content 1fr; gap: .2rem 1rem; font-size: .85rem; }}
dt {{ color: #555; }}
footer {{ margin-top: 3rem; border-top: 1px solid #ccc; padding-top: .75rem;
          font-size: .75rem; color: #555; }}
</style>
</head>
<body>
<header>
<h1>RECONX report — {esc(scan["target"])}</h1>
<dl>
<dt>Scan ID</dt><dd>{esc(scan["id"])}</dd>
<dt>Status</dt><dd>{esc(scan["status"])}</dd>
<dt>Target type</dt><dd>{esc(scan["type"])}</dd>
<dt>Created</dt><dd>{esc(_fmt(scan["created_at"]))}</dd>
<dt>Started</dt><dd>{esc(_fmt(scan["started_at"]))}</dd>
<dt>Finished</dt><dd>{esc(_fmt(scan["finished_at"]))}</dd>
<dt>Authorization</dt><dd>{esc(scan.get("authorization_note") or "-")}</dd>
<dt>Include</dt><dd>{esc(", ".join((scan.get("scope") or {}).get("includes", [])) or "-")}</dd>
<dt>Exclude</dt><dd>{esc(", ".join((scan.get("scope") or {}).get("excludes", [])) or "-")}</dd>
</dl>
</header>
{body_sections}
<footer>Generated by RECONX at {esc(datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%SZ"))} (UTC).
Only rows stored in the RECONX database are reported.</footer>
</body>
</html>
"""


def render_json(data: ReportData) -> str:
    payload = {
        "generator": "RECONX",
        "generated_at": utcnow().isoformat(timespec="seconds") + "Z",
        "coverage_note": COVERAGE_NOTE,
        "scan": data.scan,
        "counts": data.counts,
        "executions": data.executions,
        "findings": data.findings,
        "assets": data.assets,
        "endpoints": data.endpoints,
        "approvals": data.approvals,
        "artifacts": data.artifacts,
    }
    return json.dumps(payload, indent=2, ensure_ascii=False, default=str) + "\n"


def _register(database_url: str, scan_id: str, kind: str, path: Path, mime: str) -> None:
    try:
        payload = path.read_bytes()
    except OSError:
        return
    repo.add_artifact(
        database_url,
        scan_id,
        execution_id=None,
        kind=kind,
        path=str(path),
        sha256=hashlib.sha256(payload).hexdigest(),
        size=len(payload),
        mime=mime,
    )


def generate_report(settings: Settings, scan_id: str, fmt: str = "all") -> dict[str, Path]:
    """Write reports from stored rows and register each one as an artifact."""
    data = collect_report_data(settings.database_url, scan_id)
    reports_dir = settings.workspace.ensure().reports_dir
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    safe_target = "".join(
        ch if ch.isalnum() or ch in {"-", "_", "."} else "_" for ch in data.scan["target"]
    )[:60]
    outputs: dict[str, Path] = {}
    if fmt in {"md", "html", "json", "both", "all"}:
        pass
    else:
        raise ValueError("fmt must be md, html, json, both or all")
    if fmt in {"md", "both", "all"}:
        md_path = reports_dir / f"{scan_id}-{safe_target}-{stamp}.md"
        md_path.write_text(render_markdown(data), encoding="utf-8")
        outputs["markdown"] = md_path
        _register(settings.database_url, scan_id, "report", md_path, "text/markdown")
    if fmt in {"html", "both", "all"}:
        html_path = reports_dir / f"{scan_id}-{safe_target}-{stamp}.html"
        html_path.write_text(render_html(data), encoding="utf-8")
        outputs["html"] = html_path
        _register(settings.database_url, scan_id, "report", html_path, "text/html")
    if fmt in {"json", "all"}:
        json_path = reports_dir / f"{scan_id}-{safe_target}-{stamp}.json"
        json_path.write_text(render_json(data), encoding="utf-8")
        outputs["json"] = json_path
        _register(settings.database_url, scan_id, "report", json_path, "application/json")
    return outputs
