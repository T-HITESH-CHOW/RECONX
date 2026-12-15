"""Environment diagnostics."""

from __future__ import annotations

import importlib
import platform
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

from rich.console import Console
from rich.table import Table

from reconx.ai.config import ai_dependencies_available, load_ai_settings
from reconx.config.settings import Settings
from reconx.core.errors import ConfigError
from reconx.core.runner import Runner
from reconx.database.session import check_connection, migration_state
from reconx.tools.registry import ToolRegistry, load_tool_settings
from reconx.utils.redact import redact_text

PASS = "PASS"
WARNING = "WARNING"
FAIL = "FAIL"
OPTIONAL = "OPTIONAL"

REQUIRED_IMPORTS = (
    ("typer", "typer"),
    ("rich", "rich"),
    ("pydantic", "pydantic"),
    ("yaml", "PyYAML"),
    ("sqlalchemy", "SQLAlchemy"),
    ("alembic", "alembic"),
    ("networkx", "networkx"),
    ("httpx", "httpx"),
)


@dataclass
class Check:
    name: str
    status: str
    detail: str = ""
    hint: str = ""
    installed: str = ""
    latest: str = ""
    compatibility: str = ""

    @property
    def failed(self) -> bool:
        return self.status == FAIL


async def run_doctor(settings: Settings) -> list[Check]:
    checks: list[Check] = []

    version = sys.version_info
    if version >= (3, 12):
        checks.append(
            Check(
                "python",
                PASS,
                f"{platform.python_version()}; latest stable 3.15.3 (3.14 verified)",
            )
        )
    else:
        checks.append(
            Check(
                "python",
                FAIL,
                f"{platform.python_version()}",
                "RECONX needs Python 3.12 or newer (networkx 3.7 requires 3.12+)",
            )
        )

    if sys.prefix != getattr(sys, "base_prefix", sys.prefix):
        checks.append(Check("virtualenv", PASS, sys.prefix))
    else:
        checks.append(
            Check(
                "virtualenv",
                WARNING,
                "running in the system interpreter",
                "Recommended: python3 -m venv .venv && source .venv/bin/activate",
            )
        )

    missing = []
    for module, package in REQUIRED_IMPORTS:
        try:
            importlib.import_module(module)
        except ModuleNotFoundError:
            missing.append(package)
    if missing:
        checks.append(
            Check(
                "dependencies",
                FAIL,
                "missing: " + ", ".join(missing),
                "pip install -r requirements.txt",
            )
        )
    else:
        checks.append(
            Check("dependencies", PASS, f"{len(REQUIRED_IMPORTS)} core packages importable")
        )

    workspace = settings.workspace
    if workspace.is_writable():
        checks.append(Check("workspace", PASS, str(workspace.root)))
    else:
        checks.append(Check("workspace", FAIL, str(workspace.root), "Check directory permissions"))

    database_file: Path | None = None
    if settings.database_url.startswith("sqlite:///"):
        database_file = Path(settings.database_url[len("sqlite:///") :])

    # Doctor is read-only. For SQLite, a missing file must stay missing: connecting
    # would create it and turn a warning into a side effect.
    if database_file is not None and not database_file.exists():
        checks.append(
            Check(
                "database",
                WARNING,
                "database not initialized yet (no file created)",
                "reconx db init",
            )
        )
    elif database_file is not None and database_file.is_dir():
        checks.append(
            Check(
                "database",
                FAIL,
                f"{database_file} is a directory, not a database",
                "Remove or rename that directory, then run reconx db init",
            )
        )
    else:
        try:
            check_connection(settings.database_url)
            current, head = migration_state(settings.database_url)
            if current and head and current == head:
                checks.append(Check("database", PASS, f"schema {current[:12]}"))
            elif current is None:
                checks.append(
                    Check(
                        "database",
                        FAIL,
                        "database exists but has no schema",
                        "reconx db init",
                    )
                )
            else:
                checks.append(
                    Check(
                        "database",
                        WARNING,
                        f"schema {str(current)[:12]} != head {str(head)[:12]}",
                        "reconx db init",
                    )
                )
        except Exception as exc:  # noqa: BLE001
            checks.append(
                Check(
                    "database",
                    FAIL,
                    redact_text(str(exc))[:160],
                    "Check the file permissions, or move the file aside and run reconx db init",
                )
            )

    tool_settings = {}
    try:
        config_dir = Path(__file__).resolve().parents[3] / "config"
        tool_settings = load_tool_settings(config_dir / "tools.yaml")
        checks.append(Check("tool-config", PASS, "config/tools.yaml loaded"))
    except ConfigError as exc:
        checks.append(Check("tool-config", FAIL, redact_text(str(exc)), "Fix config/tools.yaml"))

    registry = ToolRegistry(Runner(), tool_settings)
    infos = await registry.probe_all()
    for name, info in infos.items():
        spec = registry.spec_for(name)
        missing = not info.available
        # External tools are optional: a missing, outdated, unsupported or
        # unreadable tool is a warning. Only required checks fail the command.
        if info.compatibility == "compatible":
            status = PASS
        elif missing and name in {"ffuf", "nuclei"}:
            status = OPTIONAL
        else:
            status = WARNING
        installed = f"v{info.version}" if info.version else ("missing" if missing else "unknown")
        detail = f"at {info.binary}" if info.binary else (info.error or "not installed")
        if info.error and info.available:
            detail = info.error
        hint = ""
        if status in {FAIL, WARNING}:
            hint = info.upgrade_hint or spec.install_hint
        checks.append(
            Check(
                f"tool:{name}",
                status,
                detail,
                hint,
                installed=installed,
                latest=(f"v{info.latest_stable}" if info.latest_stable else ""),
                compatibility=(info.compatibility or "unknown").replace("_", " "),
            )
        )

    browser = next(
        (
            (name, shutil.which(name))
            for name in (
                "google-chrome",
                "google-chrome-stable",
                "chromium",
                "chromium-browser",
            )
            if shutil.which(name)
        ),
        None,
    )
    latest_chromium = "159.0.8154.58"
    if browser is None:
        checks.append(
            Check(
                "browser",
                WARNING,
                "Chrome/Chromium not found; gowitness screenshots are unavailable",
                "Install Chromium or set chrome_path in config/tools.yaml",
            )
        )
    else:
        browser_name, browser_path = browser
        try:
            banner = subprocess.run(
                [browser_path, "--version"],
                capture_output=True,
                text=True,
                timeout=10,
                check=False,
            ).stdout
        except (OSError, subprocess.TimeoutExpired):
            banner = ""
        match = re.search(r"(\d+\.\d+\.\d+\.\d+)", banner)
        installed_chromium = match.group(1) if match else "unknown"
        installed_major = re.match(r"(\d+)", installed_chromium)
        latest_major = re.match(r"(\d+)", latest_chromium)
        browser_status = (
            PASS
            if installed_major
            and latest_major
            and int(installed_major.group(1)) >= int(latest_major.group(1))
            else WARNING
        )
        checks.append(
            Check(
                "browser",
                browser_status,
                f"{browser_name} {installed_chromium} at {browser_path}; "
                f"latest stable Chromium {latest_chromium}",
                "Upgrade Chromium with the OS package manager" if browser_status == WARNING else "",
            )
        )
    if shutil.which("chromedriver"):
        checks.append(Check("webdriver", PASS, "chromedriver is installed"))
    else:
        checks.append(
            Check(
                "webdriver",
                OPTIONAL,
                "chromedriver not installed; gowitness does not need WebDriver",
            )
        )

    ai = load_ai_settings()
    if not ai.enabled:
        checks.append(Check("ai", OPTIONAL, "disabled"))
    elif not ai.configured:
        checks.append(
            Check(
                "ai",
                WARNING,
                "enabled but OPENROUTER_API_KEY or OPENROUTER_MODEL is missing",
                "reconx setup",
            )
        )
    else:
        available, reason = ai_dependencies_available()
        if available:
            checks.append(Check("ai", PASS, f"model {ai.model}, key configured", "reconx ai test"))
        else:
            checks.append(Check("ai", WARNING, reason, "pip install -r requirements-ai.txt"))

    try:
        import textual  # noqa: F401

        checks.append(Check("tui", PASS, "textual is available"))
    except ModuleNotFoundError:
        checks.append(
            Check("tui", FAIL, "textual is not installed", "pip install -r requirements.txt")
        )

    return checks


def render_checks(checks: list[Check], console: Console | None = None) -> None:
    console = console or Console()
    regular = [check for check in checks if not check.name.startswith("tool:")]
    tools = [check for check in checks if check.name.startswith("tool:")]
    table = Table(title="RECONX doctor", show_lines=False, pad_edge=False)
    table.add_column("", width=9, no_wrap=True)
    table.add_column("Check", style="bold", no_wrap=True)
    table.add_column("Detail", overflow="fold")
    for check in regular:
        style = {PASS: "green", WARNING: "yellow", FAIL: "red", OPTIONAL: "dim"}.get(
            check.status, ""
        )
        table.add_row(check.status, check.name, check.detail, style=style)
    console.print(table)

    if tools:
        tool_table = Table(title="Tool compatibility", show_lines=False, pad_edge=False)
        tool_table.add_column("Tool", style="bold", no_wrap=True)
        tool_table.add_column("Installed", no_wrap=True)
        tool_table.add_column("Latest", no_wrap=True)
        tool_table.add_column("Compatibility", no_wrap=True)
        tool_table.add_column("Path / problem", overflow="fold")
        for check in tools:
            style = {PASS: "green", WARNING: "yellow", FAIL: "red", OPTIONAL: "dim"}.get(
                check.status, ""
            )
            tool_table.add_row(
                check.name.removeprefix("tool:"),
                check.installed,
                check.latest,
                check.compatibility,
                check.detail,
                style=style,
            )
        console.print(tool_table)

    hints = [check for check in checks if check.hint and check.status in {FAIL, WARNING}]
    if hints:
        console.print("\n[bold]Next steps[/bold]")
        for check in hints:
            console.print(f"  {check.name}: {check.hint}")

    failures = sum(1 for check in checks if check.status == FAIL)
    warnings = sum(1 for check in checks if check.status == WARNING)
    console.print(f"\n{failures} failure(s), {warnings} warning(s)")
