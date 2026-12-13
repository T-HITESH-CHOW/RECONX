"""Offline demonstration.

The demo runs the real orchestrator, runner, database, graph and report code
against a temporary workspace. The six tool binaries it uses are small
fixture scripts that RECONX writes into a temporary directory and marks
executable. They make no network requests and their output is synthetic.

This is deliberately labelled everywhere: the demo proves the pipeline works,
it does not prove that any real world asset exists.
"""

from __future__ import annotations

import os
import shutil
import stat
import tempfile
from pathlib import Path

from reconx.ai.config import AISettings
from reconx.config.settings import Settings
from reconx.core.enums import ScanStatus
from reconx.core.orchestrator import Orchestrator
from reconx.core.runner import Runner
from reconx.database import repositories as repo
from reconx.database.session import init_db
from reconx.graph.attack_surface import build_attack_surface
from reconx.graph.execution import build_execution_graph
from reconx.reporting.generator import generate_report
from reconx.scope.models import Scope
from reconx.tools.registry import ToolRegistry
from reconx.visualization.render import render_execution_graph, render_surface_tree
from reconx.visualization.timeline import render_timeline

DEMO_TARGET = "example.com"
# google-chrome is a stub so the offline demo can pass gowitness' dependency
# check on a machine without a browser. It never starts a browser.
DEMO_TOOLS = (
    "subfinder",
    "dnsx",
    "httpx",
    "waymore",
    "katana",
    "gowitness",
    "google-chrome",
)

DEMO_TOOL_SOURCE = '''#!/usr/bin/env python3
"""RECONX demo fixture tool. Makes no network requests. Synthetic output only."""
import json
import sys
from pathlib import Path

NAME = Path(sys.argv[0]).name
ARGS = sys.argv[1:]


def emit(payload):
    print(json.dumps(payload), flush=True)


def flag(*names):
    for index, arg in enumerate(ARGS):
        if arg in names and index + 1 < len(ARGS):
            return ARGS[index + 1]
    return None


if any(arg in {"-version", "--version", "-V"} for arg in ARGS) or (
    ARGS and ARGS[0] == "version"
):
    print(f"{NAME} v4.0.0-demo")
    sys.exit(0)

target = flag("-d") or "example.com"

if NAME.startswith("subfinder"):
    emit({"host": "www.example.com", "source": "demo"})
    emit({"host": "api.example.com", "source": "demo"})
elif NAME.startswith("dnsx"):
    emit({"host": "www.example.com", "a": ["192.0.2.10"], "cname": ["edge.example.com"]})
    emit({"host": "api.example.com", "a": ["192.0.2.11"]})
elif NAME.startswith("httpx"):
    emit({"url": "https://www.example.com/", "host": "www.example.com", "scheme": "https",
          "port": "443", "status_code": 200, "content_type": "text/html",
          "title": "Demo site", "webserver": "nginx", "tech": ["nginx", "React"]})
    emit({"url": "https://api.example.com/v1", "host": "api.example.com", "scheme": "https",
          "port": "443", "status_code": 401, "tech": ["FastAPI"]})
elif NAME.startswith("waymore"):
    out = flag("-oU")
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(
            "https://www.example.com/legacy\\nhttps://api.example.com/v0/users?id=1\\n",
            encoding="utf-8",
        )
elif NAME.startswith("katana"):
    emit({"request": {"method": "GET", "endpoint": "https://www.example.com/login"},
          "response": {"status_code": 200}})
    emit({"request": {"method": "POST", "endpoint": "https://www.example.com/api/login"},
          "response": {"status_code": 405}})
elif NAME.startswith("gowitness"):
    out = flag("--write-jsonl-file")
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(
            json.dumps({"url": "https://www.example.com/", "filename": "demo.png",
                        "title": "Demo site", "response_code": 200}) + "\\n",
            encoding="utf-8",
        )
'''


def prepare_fixture_tools(directory: Path) -> Path:
    """Write the demo fixture binaries and return their directory."""
    bin_dir = directory / "demo-bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in DEMO_TOOLS:
        target = bin_dir / name
        target.write_text(DEMO_TOOL_SOURCE, encoding="utf-8")
        target.chmod(target.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    return bin_dir


def build_settings(workspace: Path) -> Settings:
    return Settings.model_validate(
        {
            "app": {"workspace": str(workspace), "log_level": "WARNING"},
            "execution": {"default_timeout": 30, "poll_interval": 0.2},
        }
    )


def run_demo(workspace: Path | None = None) -> dict:
    """Run the offline demo and return a summary of what happened."""
    base = Path(tempfile.mkdtemp(prefix="reconx-demo-")) if workspace is None else Path(workspace)
    base.mkdir(parents=True, exist_ok=True)
    bin_dir = prepare_fixture_tools(base)

    original_path = os.environ.get("PATH", "")
    os.environ["PATH"] = f"{bin_dir}{os.pathsep}{original_path}"
    try:
        settings = build_settings(base / "workspace")
        settings.workspace.ensure()
        init_db(settings.database_url)

        scope = Scope.from_rules([DEMO_TARGET], allow_private=True)
        scan = repo.create_scan(
            settings.database_url,
            target=DEMO_TARGET,
            target_type="domain",
            scope=scope.to_dict(),
            authorization_note="offline demo fixture: no traffic is sent",
        )

        runner = Runner()
        registry = ToolRegistry(runner, {})
        orchestrator = Orchestrator(
            settings,
            scan.id,
            registry=registry,
            ai_settings=AISettings(enabled=False),
        )
        import asyncio

        final = asyncio.run(orchestrator.run())
        counts = repo.scan_counts(settings.database_url, scan.id)
        reports = generate_report(settings, scan.id)
        events = repo.list_events(settings.database_url, scan.id)
        graph = build_execution_graph(settings.database_url, scan.id)
        surface = build_attack_surface(settings.database_url, scan.id)

        return {
            "workspace": base,
            "scan_id": scan.id,
            "status": str(final),
            "counts": counts,
            "reports": reports,
            "execution_graph": render_execution_graph(graph),
            "surface_graph": render_surface_tree(surface),
            "timeline": render_timeline(events, limit=12),
            "synthetic": True,
        }
    finally:
        os.environ["PATH"] = original_path


def demo_ok(result: dict) -> bool:
    return result.get("status") == ScanStatus.COMPLETED and result["counts"]["assets"] > 0


def cleanup(workspace: Path) -> None:
    shutil.rmtree(workspace, ignore_errors=True)
