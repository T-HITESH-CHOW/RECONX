"""Local dashboard server.

The dashboard is optional. It binds to 127.0.0.1 only, reads the same SQLite
database as the CLI, and never holds credentials. State-changing calls need the
per-process token that is written into the page.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from reconx.core.enums import ApprovalStatus, EventType, ScanStatus
from reconx.core.events import Emitter
from reconx.dashboard import state
from reconx.database import repositories as repo

STATIC_DIR = Path(__file__).parent / "static"
LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]"}
POLL_SECONDS = 1.0


def instance_id(database_url: str) -> str:
    """Stable, non-reversible id so a launcher never reuses another workspace."""
    return hashlib.sha256(database_url.encode("utf-8")).hexdigest()[:16]


def create_app(
    database_url: str,
    scan_id: str | None = None,
    token: str | None = None,
    port: int = 8765,
    workspace: Path | None = None,
) -> FastAPI:
    app = FastAPI(title="RECONX dashboard", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.database_url = database_url
    app.state.scan_id = scan_id
    app.state.token = token or secrets.token_urlsafe(24)
    app.state.port = port
    app.state.workspace = workspace.resolve() if workspace else None
    app.state.instance = instance_id(database_url)

    def scan_or_404(scan_id: str):
        scan = repo.get_scan(database_url, scan_id)
        if scan is None:
            raise HTTPException(404, "scan not found")
        return scan

    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    # ------------------------------------------------------------- local guard
    @app.middleware("http")
    async def local_only(request: Request, call_next):
        host = request.headers.get("host", "").rsplit(":", 1)[0]
        if host not in LOCAL_HOSTS:
            return JSONResponse({"detail": "dashboard accepts local connections only"}, 403)
        origin = request.headers.get("origin")
        if origin and origin.rsplit(":", 1)[0].split("//")[-1] not in LOCAL_HOSTS:
            return JSONResponse({"detail": "origin not allowed"}, 403)
        return await call_next(request)

    # ------------------------------------------------------------------- pages
    @app.get("/", response_class=HTMLResponse)
    async def index() -> HTMLResponse:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(html.replace("__RECONX_TOKEN__", app.state.token))

    @app.get("/api/health")
    async def health() -> dict:
        return {"ok": True, "scan": app.state.scan_id, "instance": app.state.instance}

    # -------------------------------------------------------------------- scans
    @app.get("/api/scans")
    async def scans() -> dict:
        items = []
        for scan in repo.list_scans(database_url, limit=50):
            items.append(
                {
                    "id": scan.id,
                    "target": scan.target,
                    "status": scan.status,
                    "created_at": state.scan_summary(database_url, scan)["created_at"],
                }
            )
        return {"scans": items, "active": app.state.scan_id}

    @app.get("/api/scans/{scan_id}")
    async def scan_detail(scan_id: str) -> dict:
        return state.scan_summary(database_url, scan_or_404(scan_id))

    @app.get("/api/scans/{scan_id}/snapshot")
    async def scan_snapshot(scan_id: str) -> dict:
        try:
            return state.snapshot(database_url, scan_id)
        except KeyError as exc:
            raise HTTPException(404, "scan not found") from exc

    @app.get("/api/scans/{scan_id}/graph")
    async def scan_graph(scan_id: str, findings: bool = True) -> dict:
        scan_or_404(scan_id)
        return state.surface_graph(database_url, scan_id, include_findings=findings)

    @app.get("/api/scans/{scan_id}/execution")
    async def scan_execution(scan_id: str) -> dict:
        scan_or_404(scan_id)
        return state.execution_graph(database_url, scan_id)

    @app.get("/api/scans/{scan_id}/events")
    async def scan_events(scan_id: str, after: int = 0, limit: int = 300) -> dict:
        scan_or_404(scan_id)
        return state.events(database_url, scan_id, after=after, limit=min(limit, 1000))

    @app.get("/api/scans/{scan_id}/comparison")
    async def scan_comparison(scan_id: str) -> dict:
        scan_or_404(scan_id)
        return state.scan_comparison(database_url, scan_id)

    @app.get("/api/scans/{scan_id}/executions/{execution_id}")
    async def execution_detail(scan_id: str, execution_id: str) -> dict:
        """Real command, timing, exit status and bounded stdout/stderr excerpts."""
        scan_or_404(scan_id)
        execution = repo.get_execution(database_url, execution_id)
        if execution is None or execution.scan_id != scan_id:
            raise HTTPException(404, "execution not found")
        attempts = []
        for attempt in repo.list_attempts(database_url, execution.id):
            attempts.append(
                {
                    "attempt_no": attempt.attempt_no,
                    "status": attempt.status,
                    "started_at": state.stamp(attempt.started_at),
                    "finished_at": state.stamp(attempt.finished_at),
                    "exit_code": attempt.exit_code,
                    "output_lines": attempt.output_lines,
                    "output_bytes": attempt.output_bytes,
                    "truncated": attempt.truncated,
                    "error": attempt.error,
                    "stdout": _read_output(app, attempt.stdout_path),
                    "stderr": _read_output(app, attempt.stderr_path),
                }
            )
        return {
            "id": execution.id,
            "adapter": execution.adapter,
            "stage": execution.stage,
            "target": execution.target,
            "status": execution.status,
            "command": state.json_value(execution.command_json),
            "metrics": state.json_value(execution.metrics_json),
            "error": execution.error,
            "started_at": state.stamp(execution.started_at),
            "finished_at": state.stamp(execution.finished_at),
            "attempts": attempts,
        }

    # ---------------------------------------------------------------- decisions
    @app.post("/api/scans/{scan_id}/control")
    async def control(scan_id: str, request: Request) -> dict:
        _require_token(request, app)
        body = await request.json()
        action = str(body.get("action", ""))
        targets = {
            "pause": (ScanStatus.PAUSED, EventType.SCAN_PAUSED),
            "resume": (ScanStatus.RUNNING, EventType.SCAN_RESUMED),
            "cancel": (ScanStatus.CANCELLED, EventType.SCAN_CANCELLED),
        }
        if action not in targets:
            raise HTTPException(400, "action must be pause, resume or cancel")
        scan = scan_or_404(scan_id)
        status, event = targets[action]
        repo.set_scan_status(database_url, scan.id, status, finished=status is ScanStatus.CANCELLED)
        Emitter(database_url, scan.id).emit(event, source="dashboard")
        return {"scan": scan.id, "status": str(status)}

    @app.post("/api/approvals/{approval_id}")
    async def decide(approval_id: str, request: Request) -> dict:
        _require_token(request, app)
        body = await request.json()
        decision = str(body.get("decision", ""))
        mapping = {
            "approve": ApprovalStatus.APPROVED,
            "reject": ApprovalStatus.REJECTED,
        }
        if decision not in mapping:
            raise HTTPException(400, "decision must be approve or reject")
        approval = repo.get_approval(database_url, approval_id)
        if approval is None:
            raise HTTPException(404, "approval not found")
        if not repo.decide_approval(
            database_url,
            approval_id,
            mapping[decision],
            note=f"dashboard:{decision}",
            decided_by="dashboard",
        ):
            raise HTTPException(409, "approval is no longer pending")
        event = EventType.APPROVAL_GRANTED if decision == "approve" else EventType.APPROVAL_REJECTED
        Emitter(database_url, approval.scan_id).emit(
            event, approval_id=approval_id, source="dashboard"
        )
        return {"approval": approval_id, "status": decision}

    @app.get("/api/reports/{scan_id}/{index}")
    async def report_text(scan_id: str, index: int) -> dict:
        """Return one generated report. Paths must stay inside the workspace."""
        scan_or_404(scan_id)
        artifacts = [a for a in repo.list_artifacts(database_url, scan_id) if a.kind == "report"]
        if index < 0 or index >= len(artifacts):
            raise HTTPException(404, "report not found")
        path = Path(artifacts[index].path).resolve()
        if not app.state.workspace or app.state.workspace not in path.parents:
            raise HTTPException(404, "report file not available")
        if not path.is_file():
            raise HTTPException(404, "report file not available")
        return {"kind": artifacts[index].kind, "text": path.read_text(encoding="utf-8")[:200_000]}

    # ---------------------------------------------------------------- websocket
    @app.websocket("/ws/{scan_id}")
    async def ws(scan: WebSocket, scan_id: str) -> None:
        origin = scan.headers.get("origin", "")
        if origin and origin.rsplit(":", 1)[0].split("//")[-1] not in LOCAL_HOSTS:
            await scan.close(code=1008)
            return
        if repo.get_scan(database_url, scan_id) is None:
            await scan.close(code=1008)
            return
        await scan.accept()
        last_seq = 0
        last_counts: dict = {}
        try:
            snap = await asyncio.to_thread(state.snapshot, database_url, scan_id)
            last_seq = max((event["seq"] for event in snap["events"]), default=0)
            await scan.send_json({"type": "snapshot", **snap})
            while True:
                await asyncio.sleep(POLL_SECONDS)
                fresh = await asyncio.to_thread(state.events, database_url, scan_id, last_seq)
                if fresh["events"]:
                    last_seq = max(event["seq"] for event in fresh["events"])
                    await scan.send_json({"type": "events", "events": fresh["events"]})
                summary = await asyncio.to_thread(state.light_summary, database_url, scan_id)
                if summary["counts"] != last_counts or summary["status"]:
                    last_counts = summary["counts"]
                    await scan.send_json({"type": "summary", **summary})
        except WebSocketDisconnect:
            return
        except (RuntimeError, OSError):
            return

    return app


def _read_output(app: FastAPI, raw_path: str | None, limit: int = 20_000) -> str | None:
    """Read a tool log only when it stays inside this dashboard's workspace."""
    if not raw_path or not app.state.workspace:
        return None
    path = Path(raw_path).resolve()
    if app.state.workspace not in path.parents or not path.is_file():
        return None
    try:
        with path.open("r", encoding="utf-8", errors="replace") as handle:
            return handle.read(limit)
    except OSError:
        return None


def _require_token(request: Request, app: FastAPI) -> None:
    supplied = request.headers.get("x-reconx-token", "")
    if not secrets.compare_digest(supplied, app.state.token):
        raise HTTPException(403, "missing or wrong dashboard token")


def scan_of(database_url: str, scan_id: str | None) -> str | None:
    """Resolve the scan to show: the given one, else the current scan."""
    if scan_id:
        scan = repo.get_scan(database_url, scan_id)
        return scan.id if scan else None
    scan = repo.current_scan(database_url)
    return scan.id if scan else None


def serve(
    database_url: str,
    scan_id: str | None = None,
    port: int = 8765,
    open_browser: bool = True,
) -> None:
    import threading
    import webbrowser

    import uvicorn

    resolved = scan_of(database_url, scan_id)
    app = create_app(
        database_url,
        resolved,
        port=port,
        workspace=Path(database_url.split("sqlite:///")[-1]).resolve().parent,
    )
    url = f"http://127.0.0.1:{port}/"
    if open_browser:
        threading.Timer(1.0, lambda: webbrowser.open(url)).start()
    print(f"RECONX dashboard: {url}")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


def free_port(preferred: int) -> int:
    """Return the preferred port, or the next free one."""
    import socket

    for candidate in range(preferred, preferred + 20):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                probe.bind(("127.0.0.1", candidate))
            except OSError:
                continue
            return candidate
    raise OSError("no free local port found")
