"""Start the dashboard as a detached local process.

A scan should be observable while it runs, so the server must outlive the CLI
process. This module starts it in its own session and waits for the health
endpoint before reporting the URL.
"""

from __future__ import annotations

import subprocess
import sys
import time
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

from reconx.dashboard.server import free_port

HEALTH_TIMEOUT_S = 12.0


def dashboard_url(port: int) -> str:
    return f"http://127.0.0.1:{port}/"


def healthy(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"{dashboard_url(port)}api/health", timeout=1.0) as response:
            return response.status == 200
    except (urllib.error.URLError, TimeoutError, OSError):
        return False


def launch(
    scan_id: str | None,
    port: int = 8765,
    open_browser: bool = True,
    log_dir: Path | None = None,
) -> tuple[int, bool]:
    """Start the dashboard server in the background.

    Returns ``(port, started)``. When a server already answers on the chosen
    port, this reuses it instead of starting a second one.
    """
    chosen = port if healthy(port) else free_port(port)
    reused = chosen == port and healthy(port)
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
        subprocess.Popen(  # noqa: S603 - argv list, no shell
            command,
            stdout=log_file,
            stderr=subprocess.STDOUT,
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
