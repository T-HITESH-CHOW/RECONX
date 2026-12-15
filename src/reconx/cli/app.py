"""RECONX command line interface."""

from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from reconx import __version__
from reconx.ai.config import load_ai_settings, update_env_file
from reconx.config.paths import project_root
from reconx.config.settings import Settings, load_settings
from reconx.core.enums import (
    ApprovalStatus,
    EventType,
    ScanStatus,
)
from reconx.core.errors import ConfigError, DatabaseError, ScopeError
from reconx.core.events import Emitter
from reconx.database import repositories as repo
from reconx.database.session import init_db
from reconx.scope.models import Scope
from reconx.visualization.render import render_execution_graph, render_surface_tree
from reconx.visualization.timeline import render_timeline

console = Console()
app = typer.Typer(
    add_completion=False,
    no_args_is_help=False,
    invoke_without_command=True,
    rich_markup_mode="rich",
    help="RECONX — authorized reconnaissance and web security assessment.",
)
config_app = typer.Typer(help="Show or locate configuration.")
db_app = typer.Typer(help="Database management.")
tools_app = typer.Typer(help="External tool status.")
ai_app = typer.Typer(help="AI operator settings.")
scans_app = typer.Typer(help="Create and control scans (advanced).")
approvals_app = typer.Typer(help="Review operator approvals.")
graph_app = typer.Typer(help="Show execution and attack-surface graphs.")
reports_app = typer.Typer(help="Generate reports from stored evidence (advanced).")
integrations_app = typer.Typer(help="Burp Suite and Caido integration.")

for name, sub in (
    ("config", config_app),
    ("db", db_app),
    ("tools", tools_app),
    ("ai", ai_app),
    ("scans", scans_app),
    ("approvals", approvals_app),
    ("graph", graph_app),
    ("reports", reports_app),
    ("integrations", integrations_app),
):
    app.add_typer(sub, name=name)


# --------------------------------------------------------------------- helpers


def _settings(config: str | None) -> Settings:
    try:
        return load_settings(config)
    except ConfigError as exc:
        console.print(f"[red]Configuration error:[/red] {exc}")
        raise typer.Exit(2) from exc


def _ensure_database(settings: Settings) -> None:
    try:
        init_db(settings.database_url)
    except DatabaseError as exc:
        console.print(f"[red]Database error:[/red] {exc}")
        raise typer.Exit(2) from exc


def _resolve_scan(settings: Settings, scan_id: str):
    scan = repo.find_scan(settings.database_url, scan_id)
    if scan is None:
        console.print(f"[red]Scan not found:[/red] {scan_id}")
        raise typer.Exit(2)
    return scan


def _emit(settings: Settings, scan_id: str, event_type: EventType, **payload) -> None:
    Emitter(settings.database_url, scan_id).emit(event_type, **payload)


def _open_dashboard(settings: Settings, scan_id: str, no_browser: bool) -> None:
    """Start the optional dashboard. A failure never stops the scan."""
    try:
        from reconx.dashboard.launch import launch

        port, started = launch(
            scan_id, open_browser=not no_browser, database_url=settings.database_url
        )
    except Exception as exc:  # noqa: BLE001 - the scan must keep running
        console.print(f"[yellow]Dashboard unavailable:[/yellow] {exc}")
        return
    if started:
        console.print(f"dashboard: http://127.0.0.1:{port}/")
    else:
        console.print("[yellow]Dashboard did not start; the scan continues.[/yellow]")


# ------------------------------------------------------------------ root command


@app.callback(invoke_without_command=True, no_args_is_help=False)
def root(
    ctx: typer.Context,
    version: bool = typer.Option(False, "--version", "-V", help="Show the version and exit."),
    config: str = typer.Option(None, "--config", help="Path to a config YAML file."),
) -> None:
    """Start the TUI when no subcommand is given."""
    if version:
        console.print(f"RECONX {__version__}")
        raise typer.Exit()
    ctx.obj = {"config": config}
    if ctx.invoked_subcommand is None:
        settings = _settings(config)
        if not sys.stdin.isatty():
            console.print(ctx.get_help())
            raise typer.Exit()
        from reconx.ai.onboarding import first_run_needed

        if first_run_needed(settings):
            from reconx.cli.setup_wizard import run_setup

            code = run_setup(settings, first_run=True)
            if code != 0:
                raise typer.Exit(code)
            settings = _settings(config)
        _launch_tui(settings)


def _launch_tui(settings: Settings) -> None:
    _ensure_database(settings)
    from reconx.tui.app import run_tui

    run_tui(settings)


# ------------------------------------------------------------------------- setup


@app.command()
def setup(
    non_interactive: bool = typer.Option(False, "--non-interactive", help="Use current settings."),
) -> None:
    """Run the first-time setup wizard."""
    from reconx.cli.setup_wizard import run_setup

    settings = _settings(None)
    code = run_setup(settings, interactive=not non_interactive)
    raise typer.Exit(code)


@app.command()
def demo(
    workspace: str = typer.Option(
        None, "--workspace", help="Keep the demo in this directory instead of a temp directory."
    ),
) -> None:
    """Run an offline demonstration with fixture tools. No network traffic."""
    from reconx.demo import demo_ok, run_demo

    console.print(
        "[bold]Offline demo[/bold] — fixture tools, synthetic results, no network traffic.\n"
    )
    with console.status("running the pipeline ..."):
        result = run_demo(Path(workspace) if workspace else None)
    console.print(f"scan:    {result['scan_id']}")
    console.print(f"status:  {result['status']}")
    counts = result["counts"]
    console.print(
        f"assets: {counts['assets']}  endpoints: {counts['endpoints']}  events: {counts['events']}"
    )
    console.print("\n[bold]Execution graph[/bold]")
    console.print(result["execution_graph"], markup=False, highlight=False)
    console.print("\n[bold]Attack surface[/bold]")
    console.print(result["surface_graph"], markup=False, highlight=False)
    console.print("\n[bold]Timeline (last events)[/bold]")
    console.print(result["timeline"], markup=False, highlight=False)
    console.print("\n[bold]Reports[/bold]")
    for kind, path in result["reports"].items():
        console.print(f"  {kind}: {path}")
    console.print(f"\nworkspace: {result['workspace']}")
    console.print(
        "\n[yellow]The demo uses fixture tools. The discovered data is synthetic and "
        "no target was contacted.[/yellow]"
    )
    if not demo_ok(result):
        raise typer.Exit(1)


@app.command()
def doctor(
    config: str = typer.Option(None, "--config", help="Path to a config YAML file."),
) -> None:
    """Check the environment, database, tools and AI configuration."""
    from reconx.cli.doctor import render_checks, run_doctor

    settings = _settings(config)
    checks = asyncio.run(run_doctor(settings))
    render_checks(checks, console)
    if any(check.failed for check in checks):
        raise typer.Exit(1)


# ------------------------------------------------------------- primary workflow


def _confirm_authorization(yes: bool) -> None:
    if yes:
        return
    if not sys.stdin.isatty():
        console.print("[red]Authorization confirmation required.[/red] Pass --yes.")
        raise typer.Exit(2)
    console.print("RECONX sends traffic to the target. Only continue with written permission.")
    if typer.prompt("Type 'yes' to confirm you are authorized").strip().lower() != "yes":
        console.print("Aborted.")
        raise typer.Exit(2)


def _latest_scan(settings: Settings):
    scan = repo.current_scan(settings.database_url)
    if scan is None:
        console.print("[yellow]No scans yet.[/yellow] Run: reconx scan <target>")
        raise typer.Exit(2)
    return scan


def _latest_report_scan(settings: Settings):
    scan = repo.latest_completed_scan(settings.database_url) or repo.current_scan(
        settings.database_url
    )
    if scan is None:
        console.print("[yellow]No scans yet.[/yellow] Run: reconx scan <target>")
        raise typer.Exit(2)
    return scan


@app.command("scan")
def scan_target(
    target: str = typer.Argument(..., help="Authorized domain, URL, IP or CIDR."),
    allow_private: bool = typer.Option(False, "--allow-private", help="Lab addresses only."),
    exclude: list[str] = typer.Option([], "--exclude", help="Exclude rule (repeatable)."),
    note: str = typer.Option("", "--note", help="Authorization reference, e.g. ticket id."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Confirm authorization non-interactively."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open the dashboard."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Validate, run and report a complete assessment in one step."""
    _confirm_authorization(yes)
    settings = _settings(config)
    _ensure_database(settings)
    try:
        scope = Scope.from_rules([target], [*exclude], allow_private=allow_private or None)
        host = scope.check_target(target)
    except ScopeError as exc:
        console.print(f"[red]Scope error:[/red] {exc}")
        raise typer.Exit(2) from exc

    scan = repo.create_scan(
        settings.database_url,
        target=host,
        target_type=scope.target_type(target),
        scope=scope.to_dict(),
        options={
            "authorization_note": note or "operator confirmed authorization",
            "input_target": target,
        },
        authorization_note=note or "operator confirmed authorization",
    )
    Emitter(settings.database_url, scan.id).emit(
        EventType.SCAN_CREATED, target=scan.target, scope=scope.to_dict()
    )
    console.print(f"[green]Started[/green] {scan.target} · {scan.status}")

    from reconx.core.orchestrator import run_scan

    _open_dashboard(settings, scan.id, no_browser)
    final = asyncio.run(run_scan(settings, scan.id))
    counts = repo.scan_counts(settings.database_url, scan.id)
    findings = repo.list_findings(settings.database_url, scan.id)
    severities: dict[str, int] = {}
    for finding in findings:
        severities[finding.severity] = severities.get(finding.severity, 0) + 1

    outputs: dict = {}
    try:
        from reconx.reporting.generator import generate_report

        outputs = generate_report(settings, scan.id, "all")
    except Exception as exc:  # noqa: BLE001 - the scan result is still shown
        console.print(f"[yellow]Report generation failed:[/yellow] {exc}")

    console.print(f"\n[bold]Assessment {scan.target}[/bold]")
    console.print(f"status:    {final}")
    console.print(
        f"assets:    {counts['assets']}  endpoints: {counts['endpoints']}  "
        f"executions: {counts['executions']}  events: {counts['events']}"
    )
    if severities:
        summary = "  ".join(f"{key}={severities[key]}" for key in sorted(severities))
        console.print(f"findings:  {counts['findings']} ({summary})")
    else:
        console.print(f"findings:  {counts['findings']}")
    for kind, path in outputs.items():
        console.print(f"report:    {kind}: {path}")
    pending = repo.list_approvals(settings.database_url, scan.id, ApprovalStatus.PENDING)
    if pending:
        console.print(f"\n[yellow]{len(pending)} approval(s) waiting:[/yellow]")
        for approval in pending:
            console.print(f"  {approval.id}  {approval.kind:<14} {approval.title}")
        console.print("Review them in the dashboard or with: reconx approvals list")
    if final in {ScanStatus.FAILED, ScanStatus.CANCELLED}:
        raise typer.Exit(1)


@app.command("history")
def history(
    limit: int = typer.Option(20, "--limit", "-n", help="How many scans to list."),
    show_ids: bool = typer.Option(False, "--ids", help="Show internal scan ids (advanced)."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """List recent scans by target and date, newest first."""
    settings = _settings(config)
    _ensure_database(settings)
    scans = repo.list_scans(settings.database_url, limit=limit)
    if not scans:
        console.print("No scans yet. Run: reconx scan <target>")
        return
    current = repo.current_scan(settings.database_url)
    table = Table(pad_edge=False)
    if show_ids:
        table.add_column("Scan ID", no_wrap=True)
    table.add_column("Target", no_wrap=True)
    table.add_column("Status")
    table.add_column("Started")
    table.add_column("Created")
    for scan in scans:
        row = [
            scan.target + (" *" if current and current.id == scan.id else ""),
            scan.status,
            scan.started_at.strftime("%Y-%m-%d %H:%M") if scan.started_at else "-",
            scan.created_at.strftime("%Y-%m-%d %H:%M") if scan.created_at else "-",
        ]
        table.add_row(scan.id, *row) if show_ids else table.add_row(*row)
    console.print(table)
    console.print("\nOpen the current scan: reconx dashboard")


@app.command("report")
def report(
    scan_id: str = typer.Argument(None, help="Scan ID or prefix (default: the newest scan)."),
    fmt: str = typer.Option("all", "--format", help="md, html, json, both or all"),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Generate Markdown, HTML and JSON reports from stored evidence."""
    from reconx.reporting.generator import generate_report

    settings = _settings(config)
    _ensure_database(settings)
    if fmt not in {"md", "html", "json", "both", "all"}:
        console.print("[red]--format must be md, html, json, both or all[/red]")
        raise typer.Exit(2)
    scan = _resolve_scan(settings, scan_id) if scan_id else _latest_report_scan(settings)
    try:
        outputs = generate_report(settings, scan.id, fmt)
    except ValueError as exc:
        console.print(f"[red]{exc}[/red]")
        raise typer.Exit(2) from exc
    for kind, path in outputs.items():
        console.print(f"{kind}: {path}")


@app.command("stop")
def stop(
    scan_id: str = typer.Argument(None, help="Optional scan ID (default: the current scan)."),
    all_scans: bool = typer.Option(False, "--all", help="Stop every active scan."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Stop the current scan and its running tool. No scan id is needed."""
    settings = _settings(config)
    _ensure_database(settings)
    active = {ScanStatus.RUNNING, ScanStatus.PAUSED, ScanStatus.AWAITING_APPROVAL}
    running = [
        scan for scan in repo.list_scans(settings.database_url, limit=100) if scan.status in active
    ]
    if scan_id and not all_scans:
        chosen = [_resolve_scan(settings, scan_id)]
    elif all_scans:
        chosen = running
    elif len(running) <= 1:
        chosen = running
    elif sys.stdin.isatty():
        console.print("More than one scan is active. Select one by target and date:")
        for index, scan in enumerate(running, 1):
            created = scan.created_at.strftime("%Y-%m-%d %H:%M") if scan.created_at else "-"
            console.print(f"  {index}. {scan.target} · {scan.status} · {created}")
        choice = typer.prompt("Number", type=int, default=1)
        if not 1 <= choice <= len(running):
            console.print("[red]Invalid selection.[/red]")
            raise typer.Exit(2)
        chosen = [running[choice - 1]]
    else:
        console.print(
            "[yellow]More than one scan is active. Pass --all or select from reconx history.[/yellow]"
        )
        raise typer.Exit(2)
    if not chosen:
        console.print("No running scans.")
        raise typer.Exit(2)
    for scan in chosen:
        repo.set_scan_status(settings.database_url, scan.id, ScanStatus.CANCELLED, finished=True)
        Emitter(settings.database_url, scan.id).emit(EventType.SCAN_CANCELLED, source="cli")
        console.print(f"Cancelled scan of {scan.target}.")


# ------------------------------------------------------------------------ config


@config_app.command("show")
def config_show(config: str = typer.Option(None, "--config")) -> None:
    """Print the resolved configuration (secrets are hidden)."""
    settings = _settings(config)
    console.print_json(json.dumps(settings.public_dict(), indent=2, default=str))
    console.print(f"\nresolved workspace: {settings.workspace.root}")
    console.print(f"resolved database:  {settings.database_url}")


@config_app.command("path")
def config_path(config: str = typer.Option(None, "--config")) -> None:
    """Print the configuration file in use."""
    from reconx.config.settings import find_config_file

    path = find_config_file(config)
    console.print(str(path) if path else "using built-in defaults")


# ---------------------------------------------------------------------- database


@db_app.command("init")
def db_init(config: str = typer.Option(None, "--config")) -> None:
    """Create the workspace and run database migrations."""
    settings = _settings(config)
    settings.workspace.ensure()
    _ensure_database(settings)
    console.print(f"[green]Database ready:[/green] {settings.database_url}")


@db_app.command("status")
def db_status(config: str = typer.Option(None, "--config")) -> None:
    """Show the schema revision and row counts."""
    from reconx.database.session import migration_state

    settings = _settings(config)
    current, head = migration_state(settings.database_url)
    console.print(f"database: {settings.database_url}")
    console.print(f"schema:   {current or 'none'} (head {head or 'none'})")
    scans = repo.list_scans(settings.database_url, limit=1000)
    console.print(f"scans:    {len(scans)}")


# ------------------------------------------------------------------------- tools


@tools_app.command("list")
def tools_list(config: str = typer.Option(None, "--config")) -> None:
    """List known tools, their status and enabled state."""
    from reconx.core.runner import Runner
    from reconx.tools.registry import ToolRegistry, load_tool_settings

    _settings(config)
    settings_map = load_tool_settings(project_root() / "config" / "tools.yaml")
    registry = ToolRegistry(Runner(), settings_map)
    infos = asyncio.run(registry.probe_all())
    table = Table(title="Tools", pad_edge=False)
    table.add_column("Tool", no_wrap=True)
    table.add_column("Enabled")
    table.add_column("Installed")
    table.add_column("Version")
    table.add_column("Latest")
    table.add_column("Compatibility")
    table.add_column("Path")
    table.add_column("Approval")
    for name, info in infos.items():
        enabled = settings_map[name].enabled if name in settings_map else True
        table.add_row(
            name,
            "yes" if enabled else "no",
            "yes" if info.available and not info.error else "no",
            info.version or "-",
            info.latest_stable or "-",
            (info.compatibility or "-").replace("_", " "),
            info.binary or (info.error or "-"),
            "required" if info.requires_approval else "-",
        )
    console.print(table)


@tools_app.command("check")
def tools_check(config: str = typer.Option(None, "--config")) -> None:
    """Check tool availability and print install guidance."""
    from reconx.core.runner import Runner
    from reconx.tools.registry import ToolRegistry

    registry = ToolRegistry(Runner())
    infos = asyncio.run(registry.probe_all())
    unusable = 0
    warnings = 0
    for name, info in infos.items():
        compatibility = info.compatibility or "unknown"
        if compatibility == "compatible":
            console.print(
                f"[green]ok[/green]        {name} {info.version} "
                f"(latest stable {info.latest_stable})"
            )
            continue
        spec = registry.spec_for(name)
        warnings += 1
        if compatibility == "unsupported" or not info.available:
            unusable += 1
        colour = "red" if compatibility == "unsupported" else "yellow"
        console.print(
            f"[{colour}]{compatibility}[/{colour}] {name} "
            f"{info.version or 'unknown version'}; latest stable {info.latest_stable or '?'}"
        )
        if info.error:
            console.print(f"          {info.error}")
        if info.upgrade_hint:
            console.print(f"          {info.upgrade_hint}")
        if not info.available or compatibility == "unsupported":
            console.print(f"          {spec.install_hint}")
            console.print(f"          {spec.install_url}")
    if unusable:
        console.print(f"\n{unusable} tool(s) are not usable. Core RECONX still runs.")
        raise typer.Exit(1)
    if warnings:
        console.print(f"\nAll installed tools are usable; {warnings} warning(s).")
    else:
        console.print("\nAll installed tools are compatible.")


# ---------------------------------------------------------------------------- ai


@ai_app.command("setup")
def ai_setup() -> None:
    """Configure AI, or change the free model selection."""
    from reconx.ai.onboarding import run_ai_selection

    if not run_ai_selection():
        raise typer.Exit(1)


@ai_app.command("models")
def ai_models(
    limit: int = typer.Option(20, "--limit", min=1, max=100),
) -> list:
    """Discover and rank eligible free models from the live catalogue."""
    from reconx.ai.models import (
        FREE_ROUTER_ID,
        FREE_ROUTER_NOTE,
        ModelDiscoveryError,
        fetch_model_catalogue,
        rank_free_models,
    )

    try:
        models = rank_free_models(fetch_model_catalogue())
    except ModelDiscoveryError as exc:
        console.print(f"[red]FAIL[/red] {exc}")
        raise typer.Exit(1) from exc
    table = Table(title="Eligible free models", pad_edge=False)
    table.add_column("#", no_wrap=True)
    table.add_column("Model")
    table.add_column("Provider", no_wrap=True)
    table.add_column("Model ID")
    table.add_column("Context")
    table.add_column("Capabilities")
    table.add_column("Status")
    table.add_column("Score")
    for index, model in enumerate(models[:limit], 1):
        table.add_row(
            str(index),
            model.name,
            model.provider,
            model.id,
            f"{model.context_length:,}" if model.context_length else "?",
            ", ".join(model.capabilities),
            model.availability,
            f"{model.score:.1f}",
        )
    console.print(table)
    console.print("All rows have zero prompt and completion pricing.")
    console.print(f"\nRouter option: {FREE_ROUTER_ID} — {FREE_ROUTER_NOTE}")
    return models


@ai_app.command("refresh")
def ai_refresh() -> None:
    """Refresh the free model catalogue and revalidate the saved model."""
    from reconx.ai.models import FREE_ROUTER_ID

    models = ai_models(limit=20)
    settings = load_ai_settings()
    if settings.model == FREE_ROUTER_ID:
        console.print(f"Saved model: {FREE_ROUTER_ID} (router).")
        return
    current = next((model for model in models if model.id == settings.model), None)
    if current is None:
        console.print(
            f"[yellow]Saved model {settings.model} is not in the current eligible free "
            "catalogue. Run: reconx ai select[/yellow]"
        )
        return
    console.print(
        f"[green]Saved model still eligible:[/green] {current.id} · "
        f"zero price · score {current.score:.1f}"
    )


@ai_app.command("select")
def ai_select() -> None:
    """Manually select or re-test a free model."""
    from reconx.ai.onboarding import run_ai_selection

    if not run_ai_selection():
        raise typer.Exit(1)


@ai_app.command("mode")
def ai_mode(mode: str = typer.Argument(..., help="auto, manual or router")) -> None:
    """Switch model selection mode. Never switches to a paid model."""
    from reconx.ai.models import FREE_ROUTER_ID

    mode = mode.strip().lower()
    if mode not in {"auto", "manual", "router"}:
        console.print("[red]mode must be auto, manual or router[/red]")
        raise typer.Exit(2)
    settings = load_ai_settings()
    updates = {"AI_MODEL_MODE": mode}
    if mode == "router":
        updates["OPENROUTER_MODEL"] = FREE_ROUTER_ID
    update_env_file(updates)
    console.print(f"AI selection mode: {mode}")
    if mode == "router":
        console.print("OpenRouter chooses the model per request; the model can vary.")
    elif settings.model == FREE_ROUTER_ID:
        console.print(
            "[yellow]The saved model is still the openrouter/free router. "
            "Run: reconx ai select[/yellow]"
        )
    else:
        console.print(f"Pinned model: {settings.model}")


@ai_app.command("test")
def ai_test(
    model: str = typer.Option(None, "--model", help="Test this model instead of the saved one."),
) -> None:
    """Test the OpenRouter connection with the configured key."""
    from reconx.ai.provider import AIError, OpenRouterClient

    settings = load_ai_settings()
    if model:
        settings.model = model.strip()
    console.print(f"AI enabled: {settings.enabled}")
    console.print(f"model:      {settings.model or '(not set)'}")
    console.print(f"key:        {'set (not shown)' if settings.api_key else '(not set)'}")
    if not settings.configured:
        console.print("[red]AI is not configured.[/red] Run: reconx setup")
        raise typer.Exit(2)
    try:
        result = OpenRouterClient(settings).test_connection()
    except AIError as exc:
        console.print(f"[red]FAIL[/red] {exc}")
        raise typer.Exit(1) from exc
    alternatives = result.get("free_alternatives") or []
    if result.get("model_available") is False:
        console.print(
            f"[red]FAIL[/red] the model {settings.model!r} is not listed by the provider. "
            "Set OPENROUTER_MODEL to an available free model."
        )
        if alternatives:
            console.print("Free models listed now:")
            for item in alternatives:
                context = item.get("context_length")
                suffix = f" · context {context}" if context else ""
                console.print(f"  {item['id']}{suffix}")
        raise typer.Exit(1)
    if result.get("free") is not True:
        state = "is paid" if result.get("free") is False else "has no listed price"
        console.print(
            f"[red]FAIL[/red] the model {settings.model!r} {state}. RECONX uses free "
            "models only. Set OPENROUTER_MODEL to a model whose price is zero."
        )
        if alternatives:
            console.print("Free models listed now:")
            for item in alternatives:
                console.print(f"  {item['id']}")
        raise typer.Exit(1)
    if result.get("auth_ok") is not True:
        console.print("[red]FAIL[/red] the provider did not confirm the key with a completion.")
        raise typer.Exit(1)
    context = result.get("context_length")
    detail = ""
    if context:
        detail = f" · context {context} tokens"
    console.print(
        f"[green]Connected.[/green] key accepted · model available · free{detail} · "
        f"{result.get('latency_ms', '?')} ms · reply {result.get('reply', '')!r}"
    )
    try:
        validation = OpenRouterClient(settings).validate_model(settings.model)
    except AIError as exc:
        console.print(f"[red]FAIL[/red] structured response check: {exc}")
        raise typer.Exit(1) from exc
    console.print(
        f"[green]Structured response accepted[/green] · {validation.get('latency_ms', '?')} ms"
    )


@ai_app.command("analyze")
def ai_analyze(
    scan_id: str = typer.Argument(..., help="Scan with stored evidence to analyze."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Run one live analysis against stored evidence. Nothing is executed."""
    from reconx.ai.workflow import AIWorkflow

    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    ai_settings = load_ai_settings()
    if not ai_settings.configured:
        console.print("[red]AI is not configured.[/red] Run: reconx setup")
        raise typer.Exit(2)
    if not ai_settings.enabled:
        console.print("[yellow]AI_ENABLED is false; this reads evidence only.[/yellow]")
    console.print(f"model: {ai_settings.model}")
    workflow = AIWorkflow(ai_settings, settings.database_url)
    try:
        analysis, usage, error = workflow.run(scan.id)
    except Exception as exc:  # noqa: BLE001 - shown to the operator
        console.print(f"[red]FAIL[/red] {exc}")
        raise typer.Exit(1) from exc
    if error or analysis is None:
        console.print(f"[red]FAIL[/red] {error or 'no analysis'}")
        raise typer.Exit(1)
    console.print(f"[green]Analysis OK[/green] · {analysis.summary or '(no summary)'}")
    if usage:
        console.print(f"usage: {usage}")
    for title, items in (
        ("observations", analysis.observations),
        ("gaps", analysis.gaps),
        ("tool failures", analysis.tool_failures),
        ("next steps", analysis.next_steps),
    ):
        for item in items:
            console.print(f"  {title}: {item}")
    warnings = getattr(workflow, "warnings", [])
    for warning in warnings:
        console.print(f"[yellow]grounding:[/yellow] {warning}")
    if not analysis.proposals:
        console.print("proposals: none")
    for proposal in analysis.proposals:
        console.print(
            f"  proposal: {proposal.tool} {proposal.target} "
            f"risk={proposal.risk} approval={proposal.approval_required}"
        )
        console.print(f"    reason: {proposal.reason[:160]}")
        console.print(f"    evidence: {', '.join(proposal.evidence)}")
        console.print(f"    expected: {proposal.expected_outcome[:160]}")
    console.print("Nothing was executed. Approvals are created only by a scan run.")


@ai_app.command("enable")
def ai_enable() -> None:
    """Enable the AI operator (requires a configured key and model)."""
    settings = load_ai_settings()
    if not settings.configured:
        console.print("[red]Set OPENROUTER_API_KEY and OPENROUTER_MODEL first.[/red]")
        raise typer.Exit(2)
    update_env_file({"AI_ENABLED": "true"})
    console.print("[green]AI enabled.[/green]")


@ai_app.command("disable")
def ai_disable() -> None:
    """Disable the AI operator. Core reconnaissance keeps working."""
    update_env_file({"AI_ENABLED": "false"})
    console.print("AI disabled.")


@ai_app.command("status")
def ai_status() -> None:
    """Show the AI configuration without secrets."""
    settings = load_ai_settings()
    console.print_json(json.dumps(settings.public_dict(), indent=2))


# -------------------------------------------------------------------------- scans


@scans_app.command("init")
def scan_init(
    target: str = typer.Argument(..., help="Authorized domain, URL, IP or CIDR."),
    scope_extra: list[str] = typer.Option([], "--scope", help="Extra include rule (repeatable)."),
    scope_file: str = typer.Option(
        None, "--scope-file", help="Text file with include/exclude rules (see examples/scope.txt)."
    ),
    exclude: list[str] = typer.Option([], "--exclude", help="Exclude rule (repeatable)."),
    note: str = typer.Option("", "--note", help="Authorization reference, e.g. ticket id."),
    allow_private: bool = typer.Option(
        False, "--allow-private", help="Allow private/reserved target addresses (lab only)."
    ),
    no_dns_check: bool = typer.Option(False, "--no-dns-check", help="Skip DNS resolution check."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Confirm authorization non-interactively."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Create a scan for an authorized target."""
    settings = _settings(config)
    _ensure_database(settings)

    if not yes:
        if not sys.stdin.isatty():
            console.print("[red]Authorization confirmation required.[/red] Pass --yes.")
            raise typer.Exit(2)
        console.print(
            "RECONX sends traffic to the target. Only continue if you have written permission."
        )
        answer = typer.prompt("Type 'yes' to confirm you are authorized")
        if answer.strip().lower() != "yes":
            console.print("Aborted.")
            raise typer.Exit(2)
    if not note:
        note = (
            typer.prompt("Authorization reference (optional)", default="")
            if sys.stdin.isatty()
            else ""
        )

    includes = [target, *scope_extra]
    excludes = list(exclude)
    if scope_file:
        from reconx.scope.file import load_scope_file

        try:
            file_includes, file_excludes = load_scope_file(scope_file)
        except ScopeError as exc:
            console.print(f"[red]Scope file error:[/red] {exc}")
            raise typer.Exit(2) from exc
        includes = [*includes, *file_includes]
        excludes = [*excludes, *file_excludes]
    try:
        scope = Scope.from_rules(includes, excludes, allow_private=allow_private or None)
        host = scope.check_target(target)
        if no_dns_check:
            host = target
    except ScopeError as exc:
        console.print(f"[red]Scope error:[/red] {exc}")
        raise typer.Exit(2) from exc

    scan = repo.create_scan(
        settings.database_url,
        target=host,
        target_type=scope.target_type(target),
        scope=scope.to_dict(),
        options={"authorization_note": note, "input_target": target},
        authorization_note=note or "operator confirmed authorization",
    )
    Emitter(settings.database_url, scan.id).emit(
        EventType.SCAN_CREATED, target=scan.target, scope=scope.to_dict()
    )
    console.print(f"[green]Scan created:[/green] {scan.id}")
    console.print(f"target: {scan.target}")
    console.print(f"scope:  {', '.join(scope.rules.includes)}")
    if scope.rules.excludes:
        console.print(f"exclude: {', '.join(scope.rules.excludes)}")
    console.print(f"\nNext: reconx scans start {scan.id}")


@scans_app.command("list")
def scan_list(config: str = typer.Option(None, "--config")) -> None:
    """List scans."""
    settings = _settings(config)
    _ensure_database(settings)
    scans = repo.list_scans(settings.database_url)
    if not scans:
        console.print("No scans yet. Run: reconx scan <target>")
        return
    table = Table(pad_edge=False)
    table.add_column("Scan ID", no_wrap=True)
    table.add_column("Target")
    table.add_column("Status")
    table.add_column("Created")
    for scan in scans:
        table.add_row(
            scan.id,
            scan.target,
            scan.status,
            scan.created_at.strftime("%Y-%m-%d %H:%M") if scan.created_at else "-",
        )
    console.print(table)


@scans_app.command("run")
def scan_run(
    target: str = typer.Argument(..., help="Authorized domain, URL, IP or CIDR."),
    allow_private: bool = typer.Option(False, "--allow-private", help="Lab addresses only."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Confirm authorization non-interactively."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open the dashboard."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Create and run a scan in one step, with the live dashboard."""
    if not yes:
        if not sys.stdin.isatty():
            console.print("[red]Authorization confirmation required.[/red] Pass --yes.")
            raise typer.Exit(2)
        console.print("RECONX sends traffic to the target. Only continue with written permission.")
        if typer.prompt("Type 'yes' to confirm you are authorized").strip().lower() != "yes":
            console.print("Aborted.")
            raise typer.Exit(2)
    settings = _settings(config)
    _ensure_database(settings)
    try:
        scope = Scope.from_rules([target], allow_private=allow_private or None)
        host = scope.check_target(target)
    except ScopeError as exc:
        console.print(f"[red]Scope error:[/red] {exc}")
        raise typer.Exit(2) from exc
    scan = repo.create_scan(
        settings.database_url,
        target=host,
        target_type=scope.target_type(target),
        scope=scope.to_dict(),
        options={
            "authorization_note": "operator confirmed authorization",
            "input_target": target,
        },
        authorization_note="operator confirmed authorization",
    )
    Emitter(settings.database_url, scan.id).emit(
        EventType.SCAN_CREATED, target=scan.target, scope=scope.to_dict()
    )
    console.print(f"[green]Scan {scan.id}[/green] · {scan.target}")
    scan_start(scan.id, no_browser=no_browser, config=config)


@scans_app.command("start")
def scan_start(
    scan_id: str = typer.Argument(...),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open the dashboard."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Run a scan and show it live in the local dashboard."""
    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    if scan.status == ScanStatus.RUNNING:
        console.print("[yellow]This scan is already running.[/yellow]")
        raise typer.Exit(2)
    from reconx.core.orchestrator import run_scan

    _open_dashboard(settings, scan.id, no_browser)
    console.print(f"Running scan {scan.id} on {scan.target} ...")
    final = asyncio.run(run_scan(settings, scan.id))
    counts = repo.scan_counts(settings.database_url, scan.id)
    console.print(f"\nstatus: {final}")
    console.print(
        f"assets: {counts['assets']}  endpoints: {counts['endpoints']}  "
        f"findings: {counts['findings']}  events: {counts['events']}"
    )
    pending = repo.list_approvals(settings.database_url, scan.id, ApprovalStatus.PENDING)
    if pending:
        console.print(f"\n[yellow]{len(pending)} approval(s) waiting:[/yellow]")
        for approval in pending:
            console.print(f"  {approval.id}  {approval.kind:<14} {approval.title}")


@scans_app.command("status")
def scan_status(
    scan_id: str = typer.Argument(...),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Show scan state, execution history and counts."""
    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    counts = repo.scan_counts(settings.database_url, scan.id)
    console.print(f"scan:    {scan.id}")
    console.print(f"target:  {scan.target}")
    console.print(f"status:  {scan.status}")
    console.print(f"created: {scan.created_at}")
    console.print(
        f"assets: {counts['assets']}  endpoints: {counts['endpoints']}  "
        f"findings: {counts['findings']}  approvals pending: {counts['approvals_pending']}"
    )
    executions = repo.list_executions(settings.database_url, scan.id)
    if executions:
        table = Table(title="Executions", pad_edge=False)
        table.add_column("Execution", no_wrap=True)
        table.add_column("Tool")
        table.add_column("Status")
        table.add_column("Attempts")
        table.add_column("Error")
        for execution in executions:
            attempts = repo.list_attempts(settings.database_url, execution.id)
            table.add_row(
                execution.id,
                execution.adapter,
                execution.status,
                str(len(attempts)),
                (execution.error or "-")[:60],
            )
        console.print(table)
    pending = repo.list_approvals(settings.database_url, scan.id, ApprovalStatus.PENDING)
    if pending:
        console.print("\n[yellow]Pending approvals[/yellow]")
        for approval in pending:
            console.print(f"  {approval.id}  {approval.title}")


def _scan_control(scan_id: str, config: str | None, status: ScanStatus, event: EventType) -> None:
    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    if scan.status in {ScanStatus.COMPLETED, ScanStatus.CANCELLED}:
        console.print(f"[yellow]Scan already {scan.status}.[/yellow]")
        raise typer.Exit(2)
    repo.set_scan_status(settings.database_url, scan.id, status)
    _emit(settings, scan.id, event)
    console.print(f"{scan.id}: {status}")


@scans_app.command("pause")
def scan_pause(scan_id: str, config: str = typer.Option(None, "--config")) -> None:
    """Pause after the current tool finishes."""
    _scan_control(scan_id, config, ScanStatus.PAUSED, EventType.SCAN_PAUSED)


@scans_app.command("resume")
def scan_resume(scan_id: str, config: str = typer.Option(None, "--config")) -> None:
    """Resume a paused or approval-waiting scan."""
    _scan_control(scan_id, config, ScanStatus.RUNNING, EventType.SCAN_RESUMED)


@scans_app.command("cancel")
def scan_cancel(scan_id: str, config: str = typer.Option(None, "--config")) -> None:
    """Cancel a scan and terminate a running tool."""
    _scan_control(scan_id, config, ScanStatus.CANCELLED, EventType.SCAN_CANCELLED)


@scans_app.command("retry")
def scan_retry(
    scan_id: str = typer.Argument(...),
    execution_id: str = typer.Argument(...),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Retry one execution. Needs an approved retry request."""
    from reconx.core.orchestrator import request_retry, retry_execution

    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    execution = repo.get_execution(settings.database_url, execution_id)
    if execution is None:
        console.print(f"[red]Execution not found:[/red] {execution_id}")
        raise typer.Exit(2)
    try:
        report = retry_execution(settings, scan.id, execution.id)
    except PermissionError as exc:
        approval_id = request_retry(settings, scan.id, execution.id)
        _emit(settings, scan.id, EventType.APPROVAL_REQUIRED, approval_id=approval_id)
        console.print(f"[yellow]{exc}[/yellow]")
        console.print(f"Approval created: {approval_id}")
        console.print(f"  reconx approvals approve {approval_id}")
        raise typer.Exit(1) from exc
    console.print(f"retry result: {report.status}")
    if report.error:
        console.print(f"error: {report.error}")


# ---------------------------------------------------------------------- approvals


@approvals_app.command("list")
def approvals_list(
    scan_id: str = typer.Argument(None, help="Optional internal scan id."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """List approvals for the current scan, or a given internal id."""
    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id) if scan_id else _latest_scan(settings)
    approvals = repo.list_approvals(settings.database_url, scan.id)
    if not approvals:
        console.print("No approvals for this scan.")
        return
    table = Table(pad_edge=False)
    table.add_column("Approval", no_wrap=True)
    table.add_column("Kind")
    table.add_column("Title")
    table.add_column("Status")
    for approval in approvals:
        table.add_row(approval.id, approval.kind, approval.title, approval.status)
    console.print(table)


def _decide(approval_id: str, status: ApprovalStatus, note: str | None) -> None:
    settings = _settings(None)
    _ensure_database(settings)
    approval = repo.get_approval(settings.database_url, approval_id)
    if approval is None:
        console.print(f"[red]Approval not found:[/red] {approval_id}")
        raise typer.Exit(2)
    if not repo.decide_approval(settings.database_url, approval_id, status, note=note):
        console.print("[yellow]This approval is no longer pending.[/yellow]")
        raise typer.Exit(2)
    event = (
        EventType.APPROVAL_GRANTED
        if status in {ApprovalStatus.APPROVED, ApprovalStatus.MODIFIED}
        else EventType.APPROVAL_REJECTED
    )
    Emitter(settings.database_url, approval.scan_id).emit(
        event, approval_id=approval_id, kind=approval.kind
    )
    console.print(f"{approval_id}: {status}")
    if status in {ApprovalStatus.APPROVED, ApprovalStatus.MODIFIED}:
        console.print(f"Next: reconx scans start {approval.scan_id}")


@approvals_app.command("approve")
def approvals_approve(approval_id: str, note: str = typer.Option(None, "--note")) -> None:
    """Approve a proposal or retry."""
    _decide(approval_id, ApprovalStatus.APPROVED, note)


@approvals_app.command("reject")
def approvals_reject(approval_id: str, note: str = typer.Option(None, "--note")) -> None:
    """Reject a proposal or retry."""
    _decide(approval_id, ApprovalStatus.REJECTED, note)


# ------------------------------------------------------------------------- graphs


@graph_app.command("show")
def graph_show(
    scan_id: str = typer.Argument(...),
    surface: bool = typer.Option(False, "--surface", help="Show the attack-surface graph."),
    timeline: bool = typer.Option(False, "--timeline", help="Show the event timeline."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Show the execution graph (default), attack surface or timeline."""
    from reconx.graph.attack_surface import build_attack_surface
    from reconx.graph.execution import build_execution_graph

    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    if surface:
        graph = build_attack_surface(settings.database_url, scan.id)
        console.print(render_surface_tree(graph), markup=False, highlight=False)
    elif timeline:
        events = repo.list_events(settings.database_url, scan.id, limit=500)
        console.print(render_timeline(events), markup=False, highlight=False)
    else:
        graph = build_execution_graph(settings.database_url, scan.id)
        console.print(render_execution_graph(graph), markup=False, highlight=False)


# ------------------------------------------------------------------------ reports


@reports_app.command("generate")
def report_generate(
    scan_id: str = typer.Argument(...),
    fmt: str = typer.Option("all", "--format", help="md, html, json, both or all"),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Generate Markdown, HTML and JSON reports from stored evidence."""
    from reconx.reporting.generator import generate_report

    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    if fmt not in {"md", "html", "json", "both", "all"}:
        console.print("[red]--format must be md, html, json, both or all[/red]")
        raise typer.Exit(2)
    outputs = generate_report(settings, scan.id, fmt)
    for kind, path in outputs.items():
        console.print(f"{kind}: {path}")


# -------------------------------------------------------------------- integrations


@integrations_app.command("status")
def integrations_status(
    burp_url: str = typer.Option(None, "--burp-url", envvar="BURP_REST_URL"),
    burp_key: str = typer.Option(None, "--burp-key", envvar="BURP_API_KEY"),
    caido_url: str = typer.Option(None, "--caido-url", envvar="CAIDO_URL"),
    caido_token: str = typer.Option(None, "--caido-token", envvar="CAIDO_TOKEN"),
) -> None:
    """Check Burp Suite REST API and Caido GraphQL availability."""
    from reconx.integrations.burp.client import BurpClient
    from reconx.integrations.caido.client import CaidoClient

    burp = BurpClient(burp_url or "http://127.0.0.1:1337", burp_key or "")
    result = burp.health()
    console.print(f"burp:  {'ok' if result['ok'] else 'unavailable'} — {result['detail']}")
    caido = CaidoClient(caido_url or "http://127.0.0.1:8080", caido_token or "")
    result = caido.health()
    console.print(f"caido: {'ok' if result['ok'] else 'unavailable'} — {result['detail']}")


@integrations_app.command("export")
def integrations_export(
    scan_id: str = typer.Argument(...),
    target: str = typer.Option("both", "--target", help="burp, caido or both"),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Export in-scope URLs for import into Burp Suite or Caido."""
    from reconx.integrations.export import export_urls

    settings = _settings(config)
    _ensure_database(settings)
    scan = _resolve_scan(settings, scan_id)
    outputs = export_urls(settings, scan.id, target)
    for path in outputs:
        console.print(f"wrote {path}")


@app.command("dashboard")
def dashboard_command(
    scan_id: str = typer.Option(None, "--scan", help="Scan to show (default: the newest)."),
    port: int = typer.Option(8765, "--port", help="Local port; a free one is used if busy."),
    no_browser: bool = typer.Option(False, "--no-browser", help="Do not open a browser."),
    config: str = typer.Option(None, "--config"),
) -> None:
    """Open the local dashboard at http://127.0.0.1:PORT."""
    settings = _settings(config)
    _ensure_database(settings)
    from reconx.dashboard.server import free_port, scan_of, serve

    resolved = scan_of(settings.database_url, scan_id)
    if resolved is None:
        console.print("[yellow]No scans yet.[/yellow] Run: reconx scan <target>")
    chosen = free_port(port)
    if chosen != port:
        console.print(f"[yellow]Port {port} is busy; using {chosen}.[/yellow]")
    serve(settings.database_url, resolved, port=chosen, open_browser=not no_browser)


@app.command("tui")
def tui_command(config: str = typer.Option(None, "--config")) -> None:
    """Open the terminal interface."""
    settings = _settings(config)
    _launch_tui(settings)


def main() -> None:
    app()


if __name__ == "__main__":
    main()
