"""Environment diagnostics."""

from __future__ import annotations

import importlib
import platform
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
from reconx.tools.registry import SPECS, load_tool_settings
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

    @property
    def failed(self) -> bool:
        return self.status == FAIL


async def run_doctor(settings: Settings) -> list[Check]:
    checks: list[Check] = []

    version = sys.version_info
    if version >= (3, 12):
        checks.append(Check("python", PASS, f"{platform.python_version()}"))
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

    try:
        config_dir = Path(__file__).resolve().parents[3] / "config"
        load_tool_settings(config_dir / "tools.yaml")
    except ConfigError as exc:
        checks.append(Check("tool-config", FAIL, redact_text(str(exc)), "Fix config/tools.yaml"))

    runner = Runner()
    for name, spec in SPECS.items():
        info = await runner.probe(spec)
        status = PASS if info.available and not info.error else WARNING
        detail = (
            f"v{info.version} at {info.binary}"
            if info.available and not info.error
            else (info.error or "not installed")
        )
        hint = "" if info.available and not info.error else spec.install_hint
        if name in {"ffuf", "nuclei"} and not info.available:
            status = OPTIONAL
        checks.append(Check(f"tool:{name}", status, detail, hint))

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
    table = Table(title="RECONX doctor", show_lines=False, pad_edge=False)
    table.add_column("", width=9, no_wrap=True)
    table.add_column("Check", style="bold", no_wrap=True)
    table.add_column("Detail", overflow="fold")
    for check in checks:
        style = {PASS: "green", WARNING: "yellow", FAIL: "red", OPTIONAL: "dim"}.get(
            check.status, ""
        )
        table.add_row(check.status, check.name, check.detail, style=style)
    console.print(table)

    hints = [check for check in checks if check.hint and check.status in {FAIL, WARNING}]
    if hints:
        console.print("\n[bold]Next steps[/bold]")
        for check in hints:
            console.print(f"  {check.name}: {check.hint}")

    failures = sum(1 for check in checks if check.status == FAIL)
    warnings = sum(1 for check in checks if check.status == WARNING)
    console.print(f"\n{failures} failure(s), {warnings} warning(s)")
