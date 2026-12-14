"""First-time setup wizard."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import typer
import yaml
from rich.console import Console
from rich.table import Table

from reconx.ai.config import AISettings, load_ai_settings, update_env_file
from reconx.config.paths import default_data_dir, project_root
from reconx.config.settings import Settings
from reconx.core.errors import DatabaseError
from reconx.core.runner import Runner
from reconx.database.session import init_db
from reconx.tools.registry import SPECS

console = Console()


def detect_tools() -> dict[str, dict]:
    runner = Runner()
    found: dict[str, dict] = {}
    import asyncio

    async def probe_all() -> None:
        for name, spec in SPECS.items():
            info = await runner.probe(spec)
            found[name] = {
                "available": info.available,
                "binary": info.binary,
                "version": info.version,
                "error": info.error,
                "install_url": spec.install_url,
                "install_hint": spec.install_hint,
            }

    asyncio.run(probe_all())
    return found


def print_tool_table(tools: dict[str, dict]) -> None:
    table = Table(title="Security tools", show_header=True, pad_edge=False)
    table.add_column("Tool", no_wrap=True)
    table.add_column("Status", no_wrap=True)
    table.add_column("Version")
    table.add_column("Path")
    for name, info in tools.items():
        status = (
            "[green]installed[/green]"
            if info["available"] and not info["error"]
            else "[yellow]missing[/yellow]"
        )
        version = info["version"] or info["error"] or "-"
        table.add_row(name, status, str(version), str(info["binary"] or "-"))
    console.print(table)


def run_setup(
    settings: Settings,
    *,
    interactive: bool = True,
    first_run: bool = False,
    env_path: Path | None = None,
    tools_config_path: Path | None = None,
) -> int:
    env_path = env_path or Path(".env")
    tools_config_path = tools_config_path or (project_root() / "config" / "tools.yaml")
    if first_run:
        from reconx.ai.onboarding import first_run_banner

        first_run_banner()
    else:
        console.rule("RECONX setup")
        console.print(
            "This wizard configures the AI provider (optional), detects security tools,\n"
            "creates the workspace and prepares the database.\n"
        )

    # ---------------------------------------------------------------- AI setup
    if interactive:
        from reconx.ai.onboarding import configure_ai

        configure_ai(env_path, first_run=first_run)
    else:
        existing_ai = load_ai_settings(env_path)
        update_env_file(
            {
                "AI_ENABLED": "true" if existing_ai.enabled else "false",
                "AI_SETUP_COMPLETED": "true",
            },
            env_path,
        )

    # -------------------------------------------------------------- tool setup
    tools = detect_tools()
    print_tool_table(tools)

    missing = [
        name for name, info in tools.items() if not (info["available"] and not info["error"])
    ]
    if missing:
        console.print("\n[bold]Optional tools are missing.[/bold] RECONX still starts.")
        for name in missing:
            info = tools[name]
            console.print(f"  {name}: {info['install_hint']}")
            console.print(f"    {info['install_url']}")

    if interactive:
        customise = typer.confirm("Set a custom path for any tool?", default=False)
        if customise:
            customise_tool_paths(tools, tools_config_path)

    # ------------------------------------------------------------- workspace
    workspace = settings.workspace.ensure()
    console.print(f"\nWorkspace: [bold]{workspace.root}[/bold]")

    # -------------------------------------------------------------- database
    try:
        init_db(settings.database_url)
        console.print(f"Database:  [bold]{settings.database_url}[/bold]")
    except DatabaseError as exc:
        console.print(f"[red]Database setup failed:[/red] {exc}")
        return 1

    # ---------------------------------------------------------------- summary
    ai_final = load_ai_settings(env_path)
    installed = [n for n, i in tools.items() if i["available"] and not i["error"]]
    console.rule("Setup summary")
    console.print(f"Python:      {sys.version.split()[0]} ({sys.executable})")
    console.print(f"Workspace:   {workspace.root}")
    console.print(f"Database:    {settings.database_url}")
    console.print(
        f"AI:          {'enabled' if ai_final.enabled else 'disabled'}"
        + (f" ({ai_final.model})" if ai_final.enabled and ai_final.model else "")
    )
    console.print(f"Tools:       {len(installed)} of {len(tools)} installed")
    if missing:
        console.print(f"Missing:     {', '.join(missing)}")
    console.print("\nNext steps:")
    console.print("  reconx doctor")
    console.print("  reconx scan <authorized-domain>")
    console.print("  reconx")
    return 0


def customise_tool_paths(tools: dict[str, dict], config_path: Path) -> None:
    data: dict = {}
    if config_path.is_file():
        try:
            data = yaml.safe_load(config_path.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            console.print(f"[yellow]Could not read {config_path}; not changing it.[/yellow]")
            return
    section = data.setdefault("tools", {})
    for name in tools:
        path = typer.prompt(f"Binary or full path for {name} (blank = keep default)", default="")
        if path.strip():
            section.setdefault(name, {})
            section[name]["binary"] = path.strip()
    try:
        config_path.parent.mkdir(parents=True, exist_ok=True)
        config_path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")
        console.print(f"[green]Saved tool paths to {config_path}[/green]")
    except OSError as exc:
        console.print(f"[red]Could not write {config_path}: {exc}[/red]")


def default_workspace_hint() -> str:
    return str(default_data_dir())


def write_env_example_if_missing(target: Path) -> None:
    if not target.exists() and os.environ.get("RECONX_SKIP_ENV_EXAMPLE") != "1":
        update_env_file(
            {
                "AI_ENABLED": "false",
                "OPENROUTER_API_KEY": "",
                "OPENROUTER_MODEL": "",
                "AI_TIMEOUT": "60",
                "AI_MAX_TOKENS": "4096",
            },
            target,
        )


def ai_summary(settings: AISettings) -> str:
    return "enabled" if settings.enabled else "disabled"
