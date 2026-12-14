"""Compact Textual operations interface.

Every value is read from SQLite. There are no simulated metrics, no fake
progress and no invented tool output. The layout is responsive at 80x24 and
above, and every opaque surface is set explicitly.
"""

from __future__ import annotations

import json
import webbrowser
from datetime import UTC, datetime
from pathlib import Path

from rich.markup import escape
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Grid, Horizontal, Vertical
from textual.widgets import ContentSwitcher, DataTable, Static, Tree

from reconx.config.settings import Settings
from reconx.core.enums import ApprovalStatus, ScanStatus
from reconx.core.events import Emitter
from reconx.database import repositories as repo
from reconx.graph.attack_surface import build_attack_surface, surface_summary
from reconx.graph.execution import build_execution_graph
from reconx.utils.redact import redact_text

SECTIONS = [
    ("overview", "Overview"),
    ("pipeline", "Pipeline"),
    ("surface", "Surface"),
    ("results", "Results"),
    ("history", "History"),
    ("approvals", "Approvals"),
    ("activity", "Activity"),
    ("reports", "Reports"),
    ("settings", "Settings"),
]

STATUS_TONE = {
    "running": "cyan",
    "completed": "green",
    "failed": "red",
    "timed_out": "red",
    "cancelled": "red",
    "awaiting_approval": "yellow",
    "paused": "yellow",
    "pending": "grey62",
    "queued": "grey62",
    "skipped": "grey62",
    "initialized": "grey62",
}

CSS = """
Screen {
    background: #0e1116;
    color: #d7dee8;
}
#app-header {
    height: 3;
    padding: 0 1;
    background: #141a21;
    border-bottom: solid #2b3644;
    text-wrap: nowrap;
    text-overflow: ellipsis;
}
#app-header .title { color: #e8eef6; text-style: bold; }
#nav {
    height: 3;
    padding: 0 1;
    background: #10151b;
    color: #94a3b4;
    border-bottom: solid #222c38;
}
#sections {
    height: 1fr;
    background: #0e1116;
}
.pane {
    background: #0e1116;
    padding: 1;
}
#shortcut-bar {
    height: 1;
    padding: 0 1;
    background: #10151b;
    color: #8d9bac;
    border-top: solid #222c38;
}
DataTable {
    background: #0e1116;
    color: #d7dee8;
    height: 1fr;
}
DataTable > .datatable--header {
    background: #1a222c;
    color: #c8d3e0;
    text-style: bold;
}
DataTable > .datatable--cursor {
    background: #243244;
    color: #ffffff;
}
DataTable > .datatable--hover {
    background: #18222d;
}
#metrics {
    grid-size: 3;
    grid-gutter: 0 1;
    height: 7;
    margin-bottom: 1;
}
.metric {
    height: 3;
    padding: 0 1;
    background: #141a21;
    border: solid #283442;
}
.metric .metric-label { color: #8d9bac; }
.metric .metric-value { color: #e8eef6; text-style: bold; }
#overview-focus {
    height: 1;
    margin-bottom: 1;
    background: #0e1116;
    text-wrap: nowrap;
    text-overflow: ellipsis;
}
#pipeline-flow {
    height: 1;
    margin-bottom: 1;
    color: #9fb0c2;
    text-wrap: nowrap;
    text-overflow: ellipsis;
}
#pipeline-body {
    height: 1fr;
}
#pipeline-main {
    width: 1fr;
    height: 1fr;
}
#exec-inspector {
    width: 38;
    height: 1fr;
    margin-left: 1;
    padding: 0 1;
    background: #141a21;
    border: solid #283442;
    overflow-y: auto;
}
#summary {
    height: 1;
    color: #9fb0c2;
    margin-bottom: 1;
}
#surface-tree {
    height: 1fr;
    background: #0e1116;
}
#finding-detail, #approval-detail {
    height: 4;
    padding: 0 1;
    background: #141a21;
    border: solid #283442;
    overflow: hidden;
}
#settings-body {
    height: 1fr;
    padding: 0 1;
    background: #141a21;
    border: solid #283442;
    overflow-y: auto;
}
.narrow #metrics { grid-size: 2; height: 10; }
.narrow #exec-inspector { display: none; }
.tiny #nav { height: 3; }
.tiny #metrics { grid-size: 2; height: 10; }
"""


def _short(value: object, limit: int) -> str:
    text = str(value or "").replace("\n", " ").strip()
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _elapsed(scan) -> str:
    if scan is None:
        return "--:--"
    start = scan.started_at or scan.created_at
    finish = scan.finished_at or datetime.now(UTC).replace(tzinfo=None)
    seconds = max(int((finish - start).total_seconds()), 0)
    hours, rest = divmod(seconds, 3600)
    minutes, secs = divmod(rest, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}" if hours else f"{minutes:02d}:{secs:02d}"


class ReconxApp(App):
    CSS = CSS
    TITLE = "RECONX"
    SUB_TITLE = "security operations"
    ENABLE_COMMAND_PALETTE = False

    BINDINGS = [
        Binding("q", "quit", "Quit"),
        Binding("r", "refresh", "Refresh"),
        Binding("s", "start_scan", "Run scan"),
        Binding("p", "pause_scan", "Pause"),
        Binding("u", "resume_scan", "Resume"),
        Binding("x", "cancel_scan", "Cancel"),
        Binding("a", "approve", "Approve"),
        Binding("d", "reject", "Reject"),
        Binding("o", "open_report", "Open report"),
        *[
            Binding(str(index + 1), f"show('{key}')", label.title())
            for index, (key, label) in enumerate(SECTIONS)
        ],
    ]

    def __init__(self, settings: Settings) -> None:
        super().__init__()
        self.settings = settings
        self.current_scan_id: str | None = None
        self.current_node_id: str | None = None
        self.current_approval_id: str | None = None
        self.section = "overview"
        self.scan = None
        self._signatures: dict[str, tuple] = {}
        self._scans: list = []

    # ------------------------------------------------------------------ layout

    def compose(self) -> ComposeResult:
        yield Static("RECONX", id="app-header")
        yield Static("", id="nav")
        with ContentSwitcher(initial="pane-overview", id="sections"):
            with Vertical(id="pane-overview", classes="pane"):
                with Grid(id="metrics"):
                    for key in (
                        "assets",
                        "endpoints",
                        "findings",
                        "running",
                        "failed",
                        "approvals",
                    ):
                        yield Static("", id=f"metric-{key}", classes="metric")
                yield Static("", id="overview-focus")
                yield DataTable(id="overview-events")
            with Vertical(id="pane-pipeline", classes="pane"):
                yield Static("", id="pipeline-flow")
                with Horizontal(id="pipeline-body"):
                    with Vertical(id="pipeline-main"):
                        yield DataTable(id="pipeline-table")
                    yield Static("", id="exec-inspector")
            with Vertical(id="pane-surface", classes="pane"):
                yield Static("", id="summary")
                yield Tree("attack surface", id="surface-tree")
            with Vertical(id="pane-results", classes="pane"):
                yield DataTable(id="findings-table")
                yield Static("", id="finding-detail")
            with Vertical(id="pane-history", classes="pane"):
                yield DataTable(id="scans-table")
            with Vertical(id="pane-approvals", classes="pane"):
                yield DataTable(id="approvals-table")
                yield Static("", id="approval-detail")
            with Vertical(id="pane-activity", classes="pane"):
                yield DataTable(id="timeline-table")
            with Vertical(id="pane-reports", classes="pane"):
                yield DataTable(id="reports-table")
            with Vertical(id="pane-settings", classes="pane"):
                yield Static("", id="settings-body")
        yield Static("", id="shortcut-bar")

    def on_mount(self) -> None:
        self._configure_tables()
        self._restore_scan()
        self._render_nav()
        self._render_shortcuts()
        self.refresh_view(full=True)
        self.set_interval(2.0, self.refresh_tick)

    def on_resize(self, event) -> None:
        width = event.size.width
        self.screen.set_class(width < 110, "narrow")
        self.screen.set_class(width < 74, "tiny")

    def _configure_tables(self) -> None:
        scans = self.query_one("#scans-table", DataTable)
        scans.add_column("Target", width=28)
        scans.add_column("Status", width=14)
        scans.add_column("Started", width=17)
        scans.add_column("Duration", width=9)
        scans.cursor_type = "row"
        scans.zebra_stripes = True

        pipeline = self.query_one("#pipeline-table", DataTable)
        pipeline.add_column("Tool", width=18)
        pipeline.add_column("State", width=11)
        pipeline.add_column("Time", width=8)
        pipeline.add_column("Results", width=8)
        pipeline.add_column("Detail")
        pipeline.cursor_type = "row"
        pipeline.zebra_stripes = True

        findings = self.query_one("#findings-table", DataTable)
        findings.add_column("Severity", width=9)
        findings.add_column("Title")
        findings.add_column("Asset", width=24)
        findings.add_column("Status", width=12)
        findings.cursor_type = "row"
        findings.zebra_stripes = True

        events = self.query_one("#timeline-table", DataTable)
        events.add_column("Time", width=9)
        events.add_column("Event", width=24)
        events.add_column("Detail")
        events.cursor_type = "row"
        events.zebra_stripes = True

        approvals = self.query_one("#approvals-table", DataTable)
        approvals.add_column("Operation", width=28)
        approvals.add_column("Why")
        approvals.add_column("Status", width=12)
        approvals.cursor_type = "row"
        approvals.zebra_stripes = True

        reports = self.query_one("#reports-table", DataTable)
        reports.add_column("Format", width=9)
        reports.add_column("File")
        reports.add_column("Size", width=9)
        reports.cursor_type = "row"
        reports.zebra_stripes = True

        overview_events = self.query_one("#overview-events", DataTable)
        overview_events.add_column("Time", width=9)
        overview_events.add_column("Event", width=24)
        overview_events.add_column("Detail")
        overview_events.cursor_type = "row"
        overview_events.zebra_stripes = True

    def _restore_scan(self) -> None:
        scans = repo.list_scans(self.settings.database_url, limit=100)
        current = repo.current_scan(self.settings.database_url)
        self._scans = scans
        self.current_scan_id = current.id if current else (scans[0].id if scans else None)
        self.scan = (
            repo.get_scan(self.settings.database_url, self.current_scan_id)
            if self.current_scan_id
            else None
        )

    # ------------------------------------------------------------------ chrome

    def _render_nav(self) -> None:
        parts = []
        for index, (key, label) in enumerate(SECTIONS, 1):
            text = f"{index} {label}"
            parts.append(f"[bold #6ea8fe]{text}[/]" if key == self.section else text)
        self.query_one("#nav", Static).update("  ".join(parts))

    def _render_shortcuts(self) -> None:
        common = "1-9 sections  r refresh  q quit"
        extra = {
            "overview": "s run  p pause  u resume  x cancel",
            "pipeline": "↑↓ select  enter inspect",
            "surface": "↑↓ browse tree",
            "results": "↑↓ select finding",
            "history": "↑↓ select scan  enter restore",
            "approvals": "↑↓ select  a approve  d reject",
            "activity": "↑↓ inspect event",
            "reports": "↑↓ select  o open",
            "settings": "read-only",
        }[self.section]
        self.query_one("#shortcut-bar", Static).update(f"{extra}  ·  {common}")

    def _render_header(self) -> None:
        scan = self.scan
        if scan is None:
            self.query_one("#app-header", Static).update(
                "[bold #e8eef6]RECONX[/]  [#94a3b4]no scan[/]  run: reconx scan <target>"
            )
            return
        tone = STATUS_TONE.get(scan.status, "grey62")
        scope = {}
        try:
            scope = json.loads(scan.scope_json or "{}")
        except json.JSONDecodeError:
            scope = {}
        includes = len(scope.get("includes") or [])
        excludes = len(scope.get("excludes") or [])
        active = self._active_operation()
        line1 = (
            f"[bold #e8eef6]RECONX[/]  [#6ea8fe]{escape(_short(scan.target, 42))}[/]  "
            f"[{tone}]{escape(scan.status)}[/]  [#94a3b4]{_elapsed(scan)}[/]"
        )
        line2 = (
            f"[#7f8ea0]scope[/] {includes} include · {excludes} exclude  "
            f"[#7f8ea0]|[/]  [#7f8ea0]active[/] {escape(active)}"
        )
        self.query_one("#app-header", Static).update(f"{line1}\n{line2}")

    def _active_operation(self) -> str:
        if not self.current_scan_id:
            return "—"
        executions = repo.list_executions(self.settings.database_url, self.current_scan_id)
        for execution in executions:
            if execution.status in {"running", "awaiting_approval"}:
                duration = ""
                if execution.started_at:
                    seconds = int(
                        (
                            datetime.now(UTC).replace(tzinfo=None) - execution.started_at
                        ).total_seconds()
                    )
                    duration = f" · {max(seconds, 0)}s"
                return f"{execution.adapter} · {execution.stage or 'work'}{duration}"
        running_scan = self.scan and self.scan.status == "running"
        return "waiting for tool output" if running_scan else "idle"

    def refresh_tick(self) -> None:
        self.scan = (
            repo.get_scan(self.settings.database_url, self.current_scan_id)
            if self.current_scan_id
            else None
        )
        self._render_header()
        self._refresh_section(self.section)
        self._refresh_scans()

    def refresh_view(self, full: bool = False) -> None:
        try:
            if full:
                self._restore_scan()
            self.scan = (
                repo.get_scan(self.settings.database_url, self.current_scan_id)
                if self.current_scan_id
                else None
            )
            self._render_header()
            self._refresh_scans()
            if self.current_scan_id:
                self._refresh_section(self.section)
            else:
                self._empty_state()
        except Exception as exc:  # noqa: BLE001 - a refresh must not stop the UI
            self.notify(f"refresh error: {redact_text(str(exc))}", severity="error")

    def _empty_state(self) -> None:
        self.query_one("#overview-focus", Static).update(
            "[#94a3b4]No scans yet. Run[/] reconx scan <target> [#94a3b4]to start.[/]"
        )
        for key in ("assets", "endpoints", "findings", "running", "failed", "approvals"):
            self._set_metric(key, "—", "grey62")

    def _refresh_section(self, section: str) -> None:
        handlers = {
            "overview": self._refresh_overview,
            "pipeline": self._refresh_pipeline,
            "surface": self._refresh_surface,
            "results": self._refresh_results,
            "history": self._refresh_scans,
            "approvals": self._refresh_approvals,
            "activity": self._refresh_activity,
            "reports": self._refresh_reports,
            "settings": self._refresh_settings,
        }
        if self.current_scan_id:
            handlers[section]()

    # ------------------------------------------------------------------ tables

    def _rows_sig(self, table_id: str, rows: list[tuple]) -> bool:
        signature = tuple(tuple(str(cell) for cell in row) for row in rows)
        if self._signatures.get(table_id) == signature:
            return False
        self._signatures[table_id] = signature
        return True

    def _replace_rows(self, table_id: str, rows: list[tuple]) -> None:
        if not self._rows_sig(table_id, rows):
            return
        table = self.query_one(f"#{table_id}", DataTable)
        table.clear()
        for index, row in enumerate(rows):
            row = tuple(row)
            key = str(row[-1]) if len(row) > 1 else str(index)
            table.add_row(*row[:-1], key=f"{index}:{key}")
            if table.row_count == 1:
                table.move_cursor(row=0)

    def _set_metric(self, key: str, value: object, tone: str = "grey90") -> None:
        label = key.upper()
        self.query_one(f"#metric-{key}", Static).update(
            f"[#8d9bac]{label}[/]\n[bold {tone}]{escape(str(value))}[/]"
        )

    # ------------------------------------------------------------------ sections

    def _refresh_scans(self) -> None:
        self._scans = repo.list_scans(self.settings.database_url, limit=100)
        rows = [
            (
                scan.target,
                scan.status,
                scan.started_at.strftime("%m-%d %H:%M") if scan.started_at else "—",
                _elapsed(scan) if scan.started_at else "—",
                scan.id,
            )
            for scan in self._scans
        ]
        self._replace_rows("scans-table", rows)

    def _refresh_overview(self) -> None:
        scan = self.scan
        assert scan is not None
        counts = repo.scan_counts(self.settings.database_url, scan.id)
        executions = repo.list_executions(self.settings.database_url, scan.id)
        running = sum(1 for item in executions if item.status == "running")
        failed = sum(
            1 for item in executions if item.status in {"failed", "timed_out", "cancelled"}
        )
        self._set_metric("assets", counts.get("assets", 0))
        self._set_metric("endpoints", counts.get("endpoints", 0))
        self._set_metric(
            "findings", counts.get("findings", 0), "yellow" if counts.get("findings") else "grey90"
        )
        self._set_metric("running", running, "cyan" if running else "grey90")
        self._set_metric("failed", failed, "red" if failed else "grey90")
        self._set_metric(
            "approvals",
            counts.get("approvals_pending", 0),
            "yellow" if counts.get("approvals_pending") else "grey90",
        )

        self.query_one("#overview-focus", Static).update(
            f"[#7f8ea0]active[/] {escape(self._active_operation())}  "
            f"[#7f8ea0]|[/]  target {escape(scan.target)}  "
            f"[#7f8ea0]|[/]  {counts.get('executions', 0)} executions"
        )

        events = repo.list_events(self.settings.database_url, scan.id, limit=200)
        rows = []
        for event in reversed(events[-60:]):
            payload = repo.event_payload(event)
            detail = " ".join(
                f"{key}={_short(value, 60)}"
                for key, value in payload.items()
                if key in {"adapter", "tool", "value", "warning", "error", "approval_id"}
            )
            rows.append(
                (
                    event.ts.strftime("%H:%M:%S") if event.ts else "—",
                    event.type,
                    _short(detail, 90),
                    str(event.id),
                )
            )
        self._replace_rows("overview-events", rows)

    def _execution_graph(self):
        assert self.current_scan_id is not None
        return build_execution_graph(self.settings.database_url, self.current_scan_id)

    def _refresh_pipeline(self) -> None:
        graph = self._execution_graph()
        active = self._active_operation()
        target = self.scan.target if self.scan else "—"
        self.query_one("#pipeline-flow", Static).update(
            f"[#7f8ea0]TARGET[/] {escape(_short(target, 28))}  [#7f8ea0]→[/]  "
            f"{escape(active)}  [#7f8ea0]→[/]  reports"
        )
        rows = []
        for node_id, attrs in graph.nodes(data=True):
            label = str(attrs.get("label", node_id))
            status = str(attrs.get("status", "pending"))
            duration = attrs.get("duration") or 0
            results = attrs.get("results")
            result_text = "—"
            if isinstance(results, dict):
                total = sum(int(value or 0) for value in results.values())
                result_text = str(total) if total else "0"
            detail = attrs.get("error") or ""
            if not detail:
                deps = attrs.get("depends_on") or []
                detail = (
                    f"after {', '.join(str(dep).split('@')[0] for dep in deps)}"
                    if deps
                    else "input"
                )
            rows.append(
                (
                    _short(label, 20),
                    status,
                    f"{float(duration):.1f}s" if duration else "—",
                    result_text,
                    _short(detail, 60),
                    node_id,
                )
            )
        self._replace_rows("pipeline-table", rows)
        if self.current_node_id:
            self._show_node(self.current_node_id, quiet=True)
        elif rows:
            self.query_one("#exec-inspector", Static).update(
                "[#7f8ea0]Select a stage to inspect command, timing, exit code and attempts.[/]"
            )

    def _refresh_surface(self) -> None:
        graph = build_attack_surface(self.settings.database_url, self.current_scan_id or "")
        summary = surface_summary(graph)
        self.query_one("#summary", Static).update(
            "  ".join(f"[#7f8ea0]{key}[/] {value}" for key, value in sorted(summary.items()))
            or "[#94a3b4]no assets recorded[/]"
        )
        tree = self.query_one("#surface-tree", Tree)
        tree.clear()
        tree.root.expand()
        groups: dict[str, list] = {}
        for _, attrs in graph.nodes(data=True):
            groups.setdefault(str(attrs.get("kind", "unknown")), []).append(attrs)
        for kind in sorted(groups):
            branch = tree.root.add(
                f"{kind} ({len(groups[kind])})", expand=kind in {"target", "subdomain"}
            )
            for attrs in groups[kind][:40]:
                branch.add_leaf(_short(attrs.get("label", ""), 88))

    def _refresh_results(self) -> None:
        findings = repo.list_findings(self.settings.database_url, self.current_scan_id or "")
        rows = []
        for finding in findings:
            rows.append(
                (
                    finding.severity,
                    _short(finding.title, 70),
                    _short(finding.target, 30),
                    finding.status,
                    str(finding.id),
                )
            )
        self._replace_rows("findings-table", rows)
        if findings:
            first = findings[0]
            self.query_one("#finding-detail", Static).update(
                f"[#7f8ea0]source[/] {escape(first.source or '—')}  "
                f"[#7f8ea0]|[/] {escape(_short(first.title, 70))}\n"
                f"[#7f8ea0]evidence[/] {escape(_short(first.evidence_json or '{}', 160))}"
            )
        else:
            self.query_one("#finding-detail", Static).update(
                "[#94a3b4]No findings recorded for this scan.[/]"
            )

    def _refresh_approvals(self) -> None:
        approvals = repo.list_approvals(self.settings.database_url, self.current_scan_id or "")
        rows = [
            (
                _short(approval.title, 34),
                _short(self._approval_why(approval), 50),
                approval.status,
                approval.id,
            )
            for approval in approvals
        ]
        self._replace_rows("approvals-table", rows)
        if approvals:
            self.current_approval_id = self.current_approval_id or approvals[0].id
            self._show_approval(self.current_approval_id)
        else:
            self.query_one("#approval-detail", Static).update(
                "[#94a3b4]No approvals were requested.[/]"
            )

    @staticmethod
    def _approval_why(approval) -> str:
        try:
            proposal = json.loads(approval.proposal_json or "{}")
        except json.JSONDecodeError:
            proposal = {}
        return proposal.get("reason") or proposal.get("why") or approval.kind

    def _show_approval(self, approval_id: str) -> None:
        approval = repo.get_approval(self.settings.database_url, approval_id)
        if approval is None:
            return
        try:
            proposal = json.loads(approval.proposal_json or "{}")
        except json.JSONDecodeError:
            proposal = {}
        scope = (
            proposal.get("target") or proposal.get("scope") or self.scan.target
            if self.scan
            else "—"
        )
        impact = proposal.get("risk") or proposal.get("impact") or "operator decision required"
        self.query_one("#approval-detail", Static).update(
            f"[#7f8ea0]why[/] {escape(self._approval_why(approval))}\n"
            f"[#7f8ea0]scope[/] {escape(_short(scope, 64))}  "
            f"[#7f8ea0]| impact[/] {escape(_short(impact, 40))}\n"
            f"[#7f8ea0]status[/] {escape(approval.status)}  a approve · d reject"
        )

    def _refresh_activity(self) -> None:
        events = repo.list_events(self.settings.database_url, self.current_scan_id or "", limit=300)
        rows = []
        for event in reversed(events):
            payload = repo.event_payload(event)
            detail = " ".join(
                f"{key}={_short(value, 50)}"
                for key, value in payload.items()
                if key in {"adapter", "tool", "value", "warning", "error", "approval_id"}
            )
            rows.append(
                (
                    event.ts.strftime("%H:%M:%S") if event.ts else "—",
                    event.type,
                    _short(detail, 90),
                    str(event.id),
                )
            )
        self._replace_rows("timeline-table", rows)

    def _refresh_reports(self) -> None:
        artifacts = [
            artifact
            for artifact in repo.list_artifacts(
                self.settings.database_url, self.current_scan_id or ""
            )
            if artifact.kind == "report"
        ]
        rows = []
        for artifact in artifacts:
            name = str(artifact.path).split("/")[-1]
            fmt = Path(name).suffix.lstrip(".").upper() or "REPORT"
            rows.append((fmt, _short(name, 64), f"{artifact.bytes} B", artifact.path))
        self._replace_rows("reports-table", rows)

    def _refresh_settings(self) -> None:
        scan = self.scan
        if scan is None:
            return
        counts = repo.scan_counts(self.settings.database_url, scan.id)
        ai_enabled = False
        ai_model = "off"
        try:
            from reconx.ai.config import load_ai_settings

            ai = load_ai_settings()
            ai_enabled = bool(ai.enabled)
            ai_model = ai.model or "not set"
        except Exception:  # noqa: BLE001 - settings must still render
            pass
        self.query_one("#settings-body", Static).update(
            f"[#7f8ea0]workspace[/]  {escape(str(self.settings.workspace.root))}\n"
            f"[#7f8ea0]database[/]   {escape(_short(self.settings.database_url, 90))}\n"
            f"[#7f8ea0]target[/]     {escape(scan.target)}\n"
            f"[#7f8ea0]status[/]     {escape(scan.status)} · {_elapsed(scan)}\n"
            f"[#7f8ea0]scope[/]      {len(json.loads(scan.scope_json or '{}').get('includes') or [])} include · "
            f"{len(json.loads(scan.scope_json or '{}').get('excludes') or [])} exclude\n"
            f"[#7f8ea0]ai[/]         {'enabled' if ai_enabled else 'disabled'} · {escape(ai_model)}\n"
            f"[#7f8ea0]rows[/]       assets {counts.get('assets', 0)} · endpoints {counts.get('endpoints', 0)} · "
            f"findings {counts.get('findings', 0)} · events {counts.get('events', 0)}\n"
            f"[#7f8ea0]approvals[/]  {counts.get('approvals_pending', 0)} pending\n"
            f"[#7f8ea0]shortcuts[/]  q quit · r refresh · 1-9 sections"
        )

    # ------------------------------------------------------------------ selection

    def on_data_table_row_selected(self, event: DataTable.RowSelected) -> None:
        table_id = event.data_table.id or ""
        key = str(event.row_key.value) if event.row_key and event.row_key.value else ""
        if table_id == "scans-table":
            row = event.cursor_row
            if 0 <= row < len(self._scans):
                scan = self._scans[row]
                self.current_scan_id = scan.id
                self.current_node_id = None
                self.current_approval_id = None
                self.refresh_view(full=True)
                self.notify(f"Current scan: {scan.target} · {scan.status}")
        elif table_id == "pipeline-table":
            self.current_node_id = key.split(":", 1)[-1]
            self._show_node(self.current_node_id)
        elif table_id == "approvals-table":
            self.current_approval_id = key.split(":", 1)[-1]
            self._show_approval(self.current_approval_id)
        elif table_id == "reports-table":
            if key:
                self.notify(f"Report: {key.split(':', 1)[-1]}")
        elif table_id == "findings-table":
            finding = repo.get_finding(self.settings.database_url, int(key.split(":", 1)[-1]))
            if finding is not None:
                self.query_one("#finding-detail", Static).update(
                    f"[#7f8ea0]source[/] {escape(finding.source or '—')}  "
                    f"[#7f8ea0]| asset[/] {escape(finding.target)}\n"
                    f"[#7f8ea0]evidence[/] {escape(_short(finding.evidence_json or '{}', 180))}"
                )

    def _show_node(self, node_id: str, quiet: bool = False) -> None:
        graph = self._execution_graph()
        if node_id not in graph.nodes:
            return
        attrs = graph.nodes[node_id]
        execution_id = attrs.get("execution_id")
        execution = (
            repo.get_execution(self.settings.database_url, str(execution_id))
            if execution_id
            else None
        )
        results = attrs.get("results")
        lines = [
            f"[bold #e8eef6]{escape(str(attrs.get('label', node_id)))}[/]",
            f"[#7f8ea0]state[/]    {escape(str(attrs.get('status', 'pending')))}",
            f"[#7f8ea0]duration[/] {attrs.get('duration') or 0}s",
            f"[#7f8ea0]attempts[/] {attrs.get('attempts') or 0}",
            f"[#7f8ea0]exit[/]     {attrs.get('exit_code') if attrs.get('exit_code') is not None else '—'}",
        ]
        if execution is not None:
            lines.append(f"[#7f8ea0]target[/]   {escape(_short(execution.target, 40))}")
            try:
                command = json.loads(execution.command_json or "[]")
            except json.JSONDecodeError:
                command = []
            if command:
                lines.append(
                    f"[#7f8ea0]argv[/]     {escape(_short(' '.join(map(str, command)), 60))}"
                )
            if execution.started_at:
                lines.append(f"[#7f8ea0]start[/]    {execution.started_at.strftime('%H:%M:%S')}")
        error = attrs.get("error") or (execution.error if execution else None)
        if error:
            lines.append(f"[red]error[/]    {escape(redact_text(str(error))[:180])}")
        if results:
            lines.append(
                "[#7f8ea0]results[/]  "
                + " · ".join(f"{key} {value}" for key, value in results.items())
            )
        execution_id_str = str(execution_id) if execution_id else ""
        if execution_id_str:
            attempts = repo.list_attempts(self.settings.database_url, execution_id_str)
            if attempts:
                lines.append("[#7f8ea0]attempts[/]")
                for attempt in attempts:
                    line = (
                        f"  #{attempt.attempt_no} {attempt.status} "
                        f"exit={attempt.exit_code if attempt.exit_code is not None else '—'}"
                    )
                    lines.append(line)
        self.query_one("#exec-inspector", Static).update("\n".join(lines))
        if not quiet:
            self.notify(f"Stage: {attrs.get('label')}")

    # ------------------------------------------------------------------ actions

    def action_show(self, section: str) -> None:
        if section not in {key for key, _ in SECTIONS}:
            return
        self.section = section
        self.query_one("#sections", ContentSwitcher).current = f"pane-{section}"
        self._render_nav()
        self._render_shortcuts()
        self.refresh_view()

    def action_refresh(self) -> None:
        self.refresh_view(full=True)

    def _selected_scan(self):
        return self.scan if self.scan and self.scan.id == self.current_scan_id else None

    def action_start_scan(self) -> None:
        scan = self._selected_scan()
        if not scan:
            self.notify("No scan selected. Run: reconx scan <target>", severity="warning")
            return
        self.notify(f"Running {scan.target} · {scan.status}")
        self.run_worker(self._start_scan_worker(scan.id), exclusive=True)

    async def _start_scan_worker(self, scan_id: str) -> None:
        from reconx.core.orchestrator import run_scan

        try:
            final = await run_scan(self.settings, scan_id)
            self.notify(f"Scan finished: {final}")
        except Exception as exc:  # noqa: BLE001
            self.notify(f"scan error: {redact_text(str(exc))}", severity="error")
        self.refresh_view(full=True)

    def _set_status(self, status: ScanStatus, event) -> None:
        scan = self._selected_scan()
        if not scan:
            self.notify("No scan selected", severity="warning")
            return
        repo.set_scan_status(self.settings.database_url, scan.id, status)
        Emitter(self.settings.database_url, scan.id).emit(event)
        self.notify(f"{scan.target}: {status}")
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

    def _decide_selected(self, status: ApprovalStatus) -> None:
        approval_id = self.current_approval_id
        if not approval_id:
            pending = repo.list_approvals(
                self.settings.database_url,
                self.current_scan_id or "",
                ApprovalStatus.PENDING,
            )
            approval_id = pending[0].id if pending else None
        if not approval_id:
            self.notify("No pending approval", severity="warning")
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
            self.current_approval_id = None
            self.notify(f"Approval {status}")
        else:
            self.notify("Approval is no longer pending", severity="warning")
        self.refresh_view()

    def action_approve(self) -> None:
        self._decide_selected(ApprovalStatus.APPROVED)

    def action_reject(self) -> None:
        self._decide_selected(ApprovalStatus.REJECTED)

    def action_open_report(self) -> None:
        table = self.query_one("#reports-table", DataTable)
        if table.row_count == 0:
            self.notify("No reports for this scan", severity="warning")
            return
        try:
            row = table.coordinate_to_cell_key(table.cursor_coordinate).row_key
        except Exception:  # noqa: BLE001
            self.notify("Select a report first", severity="warning")
            return
        path = str(row.value).split(":", 1)[-1] if row.value else ""
        if not path or not Path(path).is_file():
            self.notify("Report file is not available", severity="warning")
            return
        webbrowser.open(Path(path).resolve().as_uri())
        self.notify(f"Opened {Path(path).name}")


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
