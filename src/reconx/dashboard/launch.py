"""Start the dashboard as a detached local process.

A scan should be observable while it runs, so the server must outlive the CLI
process. This module starts it in its own session and waits for the health
endpoint before reporting the URL.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from reconx.dashboard.server import free_port, instance_id

HEALTH_TIMEOUT_S = 12.0


def dashboard_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/"


def health(port: int) -> dict | None:
    try:
        with urllib.request.urlopen(f"{dashboard_url(port)}api/health", timeout=1.0) as response:
            if response.status != 200:
                return None
            return json.loads(response.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None


def healthy(port: int) -> bool:
    return health(port) is not None


def _serves_this_database(port: int, database_url: str | None) -> bool:
    payload = health(port)
    if payload is None:
        return False
    if database_url is None:
        return True
    return payload.get("instance") == instance_id(database_url)


def launch(
    scan_id: str | None,
    port: int = 8765,
    open_browser: bool = True,
    log_dir: Path | None = None,
    database_url: str | None = None,
) -> tuple[int, bool]:
    """Start the dashboard server in the background.

    Returns ``(port, started)``. A server on the chosen port is reused only
    when it serves the same database; another workspace gets a free port.
    """
    reused = _serves_this_database(port, database_url)
    chosen = port if reused else free_port(port)
    started = reused
    if not reused:
        command = [
            sys.executable,
            "-m",
            "reconx",
            "dashboard",
            "--port",
            str(chosen),
            "--no-browser",
        ]
        if scan_id:
            command.extend(["--scan", scan_id])
        log_path = None
        if log_dir is not None:
            log_dir.mkdir(parents=True, exist_ok=True)
            log_path = log_dir / "dashboard.log"
        log_file = open(log_path, "ab") if log_path else subprocess.DEVNULL  # noqa: SIM115
        env = None
        if database_url:
            # The detached child must read the same database as this process,
            # including when --config selected a non-default workspace.
            env = os.environ.copy()
            env["RECONX_DATABASE_URL"] = database_url
        subprocess.Popen(  # noqa: S603 - argv list, no shell
            command,
            stdout=log_file,
            stderr=subprocess.STDOUT,
            env=env,
            start_new_session=True,
            close_fds=True,
        )
        deadline = time.monotonic() + HEALTH_TIMEOUT_S
        while time.monotonic() < deadline:
            if healthy(chosen):
                started = True
                break
            time.sleep(0.25)
    if started and open_browser:
        webbrowser.open(dashboard_url(chosen))
    return chosen, started
