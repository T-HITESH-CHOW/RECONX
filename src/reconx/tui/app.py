"""Textual terminal interface.

Every value shown here is read from the database. There are no simulated
metrics and no fake progress.
"""

from __future__ import annotations

import json

from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical
from textual.widgets import (
    DataTable,
    Footer,
    Header,
    Static,
    TabbedContent,
    TabPane,
    Tree,
)

from reconx.config.settings import Settings
from reconx.core.enums import ApprovalStatus, ScanStatus
from reconx.core.events import Emitter
from reconx.database import repositories as repo
from reconx.graph.attack_surface import build_attack_surface, surface_summary
from reconx.graph.execution import build_execution_graph
from reconx.utils.redact import redact_text
from reconx.visualization.render import render_execution_graph, render_surface_tree

CSS = """
Screen { background: #000000; color: #d0d0d0; }
Header { background: #111111; color: #e0e0e0; }
Footer { background: #111111; color: #a0a0a0; }
TabbedContent { height: 1fr; }
TabPane { padding: 0 1; }
DataTable { height: 1fr; background: #000000; }
DataTable > .datatable--header { background: #1a1a1a; color: #ffffff; }
DataTable > .datatable--cursor { background: #333333; color: #ffffff; }
#graph { height: 2fr; border: solid #333333; padding: 0 1; overflow: auto; }
#inspector { height: 1fr; border: solid #333333; padding: 0 1; overflow-y: auto; }
#status-line { height: 1; color: #888888; }
#surface-tree { height: 1fr; }
#summary { height: 3; color: #aaaaaa; border: solid #222222; padding: 0 1; }
"""


class ReconxApp(App):
    CSS = CSS
    TITLE = "RECONX"
    SUB_TITLE = "authorized reconnaissance"

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("s", "start_scan", "Start"),
        Binding("p", "pause_scan", "Pause"),
        Binding("u", "resume_scan", "Resume"),
        Binding("x", "cancel_scan", "Cancel"),
        Binding("a", "approve", "Approve"),
        Binding("d", "reject", "Reject"),
        Binding("tab", "focus_next", "Next"),
    ]

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.current_scan_id: str | None = None
        self.current_node_id: str | None = None

    # ------------------------------------------------------------------ layout

    def compose(self) -> ComposeResult:
        yield Header()
        with TabbedContent(initial="tab-scans"):
            with TabPane("Scans", id="tab-scans"):
                yield DataTable(id="scans-table")
                yield Static("", id="status-line")
            with TabPane("Execution", id="tab-execution"):
                with Horizontal():
                    with Vertical():
                        yield Static("", id="exec-graph", classes="graph")
                        yield DataTable(id="nodes-table")
                    yield Static("", id="exec-inspector")
            with TabPane("Surface", id="tab-surface"):
                yield Static("", id="summary")
                yield Tree("attack surface", id="surface-tree")
            with TabPane("Findings", id="tab-findings"):
                yield DataTable(id="findings-table")
            with TabPane("Timeline", id="tab-timeline"):
                yield DataTable(id="timeline-table")
            with TabPane("Approvals", id="tab-approvals"):
                yield DataTable(id="approvals-table")
            with TabPane("Reports", id="tab-reports"):
                yield DataTable(id="reports-table")
        yield Footer()

    def on_mount(self) -> None:
        scans = self.query_one("#scans-table", DataTable)
        scans.add_columns("Scan", "Target", "Status", "Created")
        scans.cursor_type = "row"
        nodes = self.query_one("#nodes-table", DataTable)
        nodes.add_columns("Node", "Kind", "Status", "Attempts", "Duration", "Error")
        nodes.cursor_type = "row"
        timeline = self.query_one("#timeline-table", DataTable)
        timeline.add_columns("Time", "Event", "Detail")
        timeline.cursor_type = "row"
        approvals = self.query_one("#approvals-table", DataTable)
        approvals.add_columns("Approval", "Kind", "Title", "Status")
        approvals.cursor_type = "row"
        findings = self.query_one("#findings-table", DataTable)
        findings.add_columns("Severity", "Title", "Target", "Source", "Status")
        reports = self.query_one("#reports-table", DataTable)
        reports.add_columns("Kind", "Path", "Bytes")
        self.refresh_view()
        self.set_interval(2.0, self.refresh_view)

    # ------------------------------------------------------------------ refresh

    def refresh_view(self) -> None:
        try:
            self._refresh_scans()
            if self.current_scan_id:
                self._refresh_execution()
                self._refresh_surface()
                self._refresh_timeline()
                self._refresh_findings()
                self._refresh_approvals()
                self._refresh_reports()
        except Exception as exc:  # noqa: BLE001 - a UI refresh must not kill the app
            self.query_one("#status-line", Static).update(f"refresh error: {redact_text(str(exc))}")

    def _refresh_scans(self) -> None:
        table = self.query_one("#scans-table", DataTable)
        scans = repo.list_scans(self.settings.database_url, limit=50)
        cursor = table.cursor_row
        table.clear()
        for scan in scans:
            table.add_row(
                scan.id,
                scan.target,
                scan.status,
                scan.created_at.strftime("%Y-%m-%d %H:%M") if scan.created_at else "-",
                key=scan.id,
            )
        if scans and self.current_scan_id is None:
            self.current_scan_id = scans[0].id
        if scans and cursor < len(scans):
            table.move_cursor(row=cursor)
        status = self.query_one("#status-line", Static)
        if not scans:
            status.update("No scans. Use: reconx scan <target>")
        else:
            counts = (
                repo.scan_counts(self.settings.database_url, self.current_scan_id)
                if self.current_scan_id
                else {}
            )
            status.update(
                f"current: {self.current_scan_id}  assets={counts.get('assets', 0)} "
                f"endpoints={counts.get('endpoints', 0)} findings={counts.get('findings', 0)} "
                f"pending approvals={counts.get('approvals_pending', 0)}"
            )

    def _refresh_execution(self) -> None:
        assert self.current_scan_id is not None
        graph = build_execution_graph(self.settings.database_url, self.current_scan_id)
        self.query_one("#exec-graph", Static).update(render_execution_graph(graph))
        table = self.query_one("#nodes-table", DataTable)
        table.clear()
        for node_id, attrs in graph.nodes(data=True):
            attempts = str(attrs.get("attempts") or 0)
            duration = attrs.get("duration") or 0
            table.add_row(
                str(attrs.get("label", node_id)),
                str(attrs.get("kind", "")),
                str(attrs.get("status", "")),
                attempts,
                f"{float(duration):.1f}s" if duration else "-",
                str(attrs.get("error") or "-")[:48],
                key=node_id,
            )

    def _refresh_surface(self) -> None:
        assert self.current_scan_id is not None
        graph = build_attack_surface(self.settings.database_url, self.current_scan_id)
        summary = surface_summary(graph)
        self.query_one("#summary", Static).update(
            "  ".join(f"{key}={value}" for key, value in sorted(summary.items())) or "no assets"
        )
        tree = self.query_one("#surface-tree", Tree)
        tree.clear()
        tree.root.expand()
        for line in render_surface_tree(graph, max_nodes=200).splitlines():
            if line.strip():
                tree.root.add_leaf(line.strip())

    def _refresh_timeline(self) -> None:
        assert self.current_scan_id is not None
        table = self.query_one("#timeline-table", DataTable)
        table.clear()
        events = repo.list_events(self.settings.database_url, self.current_scan_id, limit=300)
        for event in reversed(events):
            try:
                payload = json.loads(event.payload_json or "{}")
            except json.JSONDecodeError:
                payload = {}
            detail = "  ".join(
                f"{key}={str(value)[:60]}"
                for key, value in payload.items()
                if key in {"adapter", "tool", "value", "warning", "error", "approval_id"}
            )
            table.add_row(
                event.ts.strftime("%H:%M:%S") if event.ts else "-",
                event.type,
                detail,
                key=str(event.id),
            )

    def _refresh_findings(self) -> None:
        assert self.current_scan_id is not None
        table = self.query_one("#findings-table", DataTable)
        table.clear()
        for finding in repo.list_findings(self.settings.database_url, self.current_scan_id):
            table.add_row(
                finding.severity,
                finding.title[:60],
                finding.target[:60],
                finding.source,
                finding.status,
                key=str(finding.id),
            )

    def _refresh_reports(self) -> None:
        assert self.current_scan_id is not None
        table = self.query_one("#reports-table", DataTable)
        table.clear()
        artifacts = [
            artifact
            for artifact in repo.list_artifacts(self.settings.database_url, self.current_scan_id)
            if artifact.kind == "report"
        ]
        for artifact in artifacts:
            table.add_row(
                artifact.kind,
                artifact.path,
                str(artifact.bytes),
                key=str(artifact.id),
            )

    def _refresh_approvals(self) -> None:
        assert self.current_scan_id is not None
        table = self.query_one("#approvals-table", DataTable)
        cursor = table.cursor_row
        table.clear()
        approvals = repo.list_approvals(self.settings.database_url, self.current_scan_id)
        for approval in approvals:
            table.add_row(
                approval.id,
                approval.kind,
                approval.title,
                approval.status,
                key=approval.id,
            )
        if approvals and cursor < len(approvals):
            table.move_cursor(row=cursor)

    # ------------------------------------------------------------------- events

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        table_id = event.data_table.id
        key = str(event.row_key.value) if event.row_key and event.row_key.value else ""
        if not key:
            return
        if table_id == "scans-table":
            self.current_scan_id = key
            self.refresh_view()
        elif table_id == "nodes-table":
            self.current_node_id = key
            self._show_node(key)

    def _show_node(self, node_id: str) -> None:
        assert self.current_scan_id is not None
        graph = build_execution_graph(self.settings.database_url, self.current_scan_id)
        if node_id not in graph.nodes:
            return
        attrs = graph.nodes[node_id]
        lines = [
            f"[b]{attrs.get('label')}[/b]",
            f"node:      {node_id}",
            f"kind:      {attrs.get('kind')}",
            f"status:    {attrs.get('status')}",
            f"execution: {attrs.get('execution_id') or '-'}",
            f"attempts:  {attrs.get('attempts')}",
            f"duration:  {attrs.get('duration')}s",
            f"exit code: {attrs.get('exit_code')}",
        ]
        error = attrs.get("error")
        if error:
            lines.append(f"error:     {redact_text(str(error))[:300]}")
        metrics = attrs.get("metrics") or {}
        if metrics:
            lines.append("metrics:")
            for key, value in list(metrics.items())[:12]:
                lines.append(f"  {key}: {value}")
        execution_id = attrs.get("execution_id")
        if execution_id:
            attempts = repo.list_attempts(self.settings.database_url, str(execution_id))
            if attempts:
                lines.append("attempt history:")
                for attempt in attempts:
                    lines.append(
                        f"  #{attempt.attempt_no} {attempt.status} exit={attempt.exit_code} "
                        f"lines={attempt.output_lines} truncated={attempt.truncated}"
                    )
                    if attempt.stdout_path:
                        lines.append(f"     stdout: {attempt.stdout_path}")
        self.query_one("#exec-inspector", Static).update("\n".join(lines))

    # ------------------------------------------------------------------ actions

    def action_refresh(self) -> None:
        self.refresh_view()

    def _selected_scan(self) -> str | None:
        return self.current_scan_id

    def action_start_scan(self) -> None:
        scan_id = self._selected_scan()
        if not scan_id:
            self.notify("No scan selected", severity="warning")
            return
        self.notify(f"starting {scan_id}")
        self.run_worker(self._start_scan_worker(scan_id), exclusive=True)

    async def _start_scan_worker(self, scan_id: str) -> None:
        from reconx.core.orchestrator import run_scan

        try:
            final = await run_scan(self.settings, scan_id)
            self.notify(f"{scan_id}: {final}")
        except Exception as exc:  # noqa: BLE001
            self.notify(f"scan error: {redact_text(str(exc))}", severity="error")
        self.refresh_view()

    def _set_status(self, status: ScanStatus, event) -> None:
        scan_id = self._selected_scan()
        if not scan_id:
            return
        repo.set_scan_status(self.settings.database_url, scan_id, status)
        Emitter(self.settings.database_url, scan_id).emit(event)
        self.notify(f"{scan_id}: {status}")
        self.refresh_view()

    def action_pause_scan(self) -> None:
        from reconx.core.enums import EventType

        self._set_status(ScanStatus.PAUSED, EventType.SCAN_PAUSED)

    def action_resume_scan(self) -> None:
        from reconx.core.enums import EventType

        self._set_status(ScanStatus.RUNNING, EventType.SCAN_RESUMED)

    def action_cancel_scan(self) -> None:
        from reconx.core.enums import EventType

        self._set_status(ScanStatus.CANCELLED, EventType.SCAN_CANCELLED)

    def _approval_cursor(self) -> str | None:
        table = self.query_one("#approvals-table", DataTable)
        if table.row_count == 0:
            return None
        try:
            row = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        except Exception:  # noqa: BLE001
            return None
        return str(row.value) if row.value else None

    def _decide_selected(self, status: ApprovalStatus) -> None:
        approval_id = self._approval_cursor()
        if not approval_id:
            self.notify("No approval selected", severity="warning")
            return
        approval = repo.get_approval(self.settings.database_url, approval_id)
        if approval is None:
            return
        if repo.decide_approval(self.settings.database_url, approval_id, status):
            from reconx.core.enums import EventType

            event = (
                EventType.APPROVAL_GRANTED
                if status == ApprovalStatus.APPROVED
                else EventType.APPROVAL_REJECTED
            )
            Emitter(self.settings.database_url, approval.scan_id).emit(
                event, approval_id=approval_id
            )
            self.notify(f"{approval_id}: {status}")
        else:
            self.notify("approval is no longer pending", severity="warning")
        self.refresh_view()

    def action_approve(self) -> None:
        self._decide_selected(ApprovalStatus.APPROVED)

    def action_reject(self) -> None:
        self._decide_selected(ApprovalStatus.REJECTED)


def run_tui(settings: Settings) -> None:
    """Entry point used by the CLI."""
    repo.list_scans(settings.database_url, limit=1)
    ReconxApp(settings).run()


if __name__ == "__main__":  # pragma: no cover
    from reconx.config.settings import load_settings
    from reconx.database.session import init_db

    _settings = load_settings()
    init_db(_settings.database_url)
    run_tui(_settings)
