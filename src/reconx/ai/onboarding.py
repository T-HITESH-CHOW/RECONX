"""Interactive AI onboarding and free-model selection.

This module is the single implementation used by first launch and by
``reconx setup`` / ``reconx ai setup``. It uses the existing provider and
configuration modules.
"""

from __future__ import annotations

import sys
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

from reconx.ai.config import AISettings, load_ai_settings, read_env_file, update_env_file
from reconx.ai.credentials import store_secret
from reconx.ai.models import (
    FREE_ROUTER_ID,
    FREE_ROUTER_NOTE,
    FreeModel,
    ModelDiscoveryError,
    fetch_model_catalogue,
    model_by_id,
    rank_free_models,
)
from reconx.ai.provider import AIError, OpenRouterClient
from reconx.config.paths import default_data_dir
from reconx.config.settings import Settings

console = Console()

ENV_PATH = Path(".env")
MAX_AUTO_CANDIDATES = 3


def key_is_plausible(value: str) -> bool:
    value = value.strip()
    return (
        len(value) >= 20
        and value.startswith("sk-or-")
        and not any(char.isspace() for char in value)
    )


def first_run_needed(settings: Settings, env_path: Path | None = None) -> bool:
    """Return True only when there is no usable or intentionally disabled setup."""
    path = env_path or ENV_PATH
    values = read_env_file(path)
    ai = load_ai_settings(path)
    if ai.setup_completed:
        return False
    # A complete existing configuration must never trigger the key prompt again.
    if ai.enabled and ai.api_key and ai.model:
        return False
    if path.exists() and ("AI_ENABLED" in values or "OPENROUTER_API_KEY_REF" in values):
        # An intentionally disabled setup is complete. An enabled but
        # incomplete setup should offer the missing step.
        return bool(ai.enabled and not ai.configured)
    # An existing installation already has a database and must keep working.
    if settings.workspace.db_path.exists():
        return False
    return True


def _disable_ai(env_path: Path, *, skip_note: str | None = None) -> bool:
    update_env_file(
        {"AI_ENABLED": "false", "AI_SETUP_COMPLETED": "true"},
        env_path,
    )
    if skip_note:
        console.print(f"[yellow]{skip_note}[/yellow]")
    console.print("[green]AI is disabled.[/green] Reconnaissance and reports keep working.")
    return True


def _ask_key(existing: AISettings) -> str | None:
    if existing.api_key:
        console.print("An OpenRouter API key is already configured (value hidden).")
        if typer.confirm("Keep the existing key?", default=True):
            return existing.api_key
    for _ in range(3):
        try:
            key = typer.prompt("OpenRouter API key", hide_input=True).strip()
        except (KeyboardInterrupt, EOFError, typer.Abort):
            return None
        if not key:
            console.print("[yellow]The key cannot be empty.[/yellow]")
            continue
        if not key_is_plausible(key):
            console.print(
                "[yellow]That key does not look like an OpenRouter key. "
                "Expected a value that starts with 'sk-or-'.[/yellow]"
            )
            continue
        return key
    return None


def _catalogue() -> list[dict] | None:
    try:
        with console.status("Reading the free OpenRouter model catalogue ..."):
            return fetch_model_catalogue()
    except ModelDiscoveryError as exc:
        console.print(f"[yellow]Model discovery failed:[/yellow] {exc}")
        return None


def _print_models(models: list[FreeModel]) -> None:
    table = Table(title="Eligible free models", pad_edge=False)
    table.add_column("#", no_wrap=True)
    table.add_column("Model")
    table.add_column("Provider", no_wrap=True)
    table.add_column("Model ID")
    table.add_column("Context")
    table.add_column("Capabilities")
    table.add_column("Free")
    table.add_column("Status")
    table.add_column("Score", no_wrap=True)
    for index, model in enumerate(models, 1):
        table.add_row(
            str(index),
            model.name,
            model.provider,
            model.id,
            f"{model.context_length:,}" if model.context_length else "?",
            ", ".join(model.capabilities),
            "zero prompt + completion",
            model.availability,
            f"{model.score:.1f}",
        )
    console.print(table)
    console.print("All listed models have zero prompt and completion pricing.")
    console.print(f"\n0. {FREE_ROUTER_ID} — {FREE_ROUTER_NOTE}")


def _select_manual(models: list[FreeModel]) -> FreeModel | None:
    if not models:
        console.print("[yellow]No eligible pinned free model is available now.[/yellow]")
        return None
    _print_models(models)
    try:
        choice = typer.prompt("Model number (0 = free router, blank = cancel)", default="")
    except (KeyboardInterrupt, EOFError, typer.Abort):
        return None
    choice = choice.strip()
    if not choice:
        return None
    if not choice.isdigit() or int(choice) > len(models):
        console.print("[red]Invalid model number.[/red]")
        return None
    if int(choice) == 0:
        return FreeModel(
            id=FREE_ROUTER_ID,
            name="OpenRouter free router",
            provider="openrouter",
            context_length=0,
            pricing={"prompt": 0.0, "completion": 0.0, "request": 0.0},
            capabilities=("text", "router"),
            availability="router",
            score=0.0,
            notes=FREE_ROUTER_NOTE,
        )
    return models[int(choice) - 1]


def _save_choice(
    env_path: Path,
    *,
    key: str,
    model: FreeModel,
    mode: str,
) -> None:
    reference, plaintext = store_secret(key)
    updates = {
        "AI_ENABLED": "true",
        "AI_SETUP_COMPLETED": "true",
        "OPENROUTER_MODEL": model.id,
        "AI_MODEL_MODE": mode,
    }
    if reference:
        updates["OPENROUTER_API_KEY_REF"] = reference
        updates["OPENROUTER_API_KEY"] = ""
    else:
        updates["OPENROUTER_API_KEY"] = plaintext
    update_env_file(updates, env_path)
    console.print(f"[green]Saved model:[/green] {model.name} ({model.id})")
    console.print(f"Selection mode: {mode}. API key stored securely (value hidden).")


def _validate_choice(
    client: OpenRouterClient,
    model: FreeModel,
    entries: list[dict],
    *,
    ask: bool,
) -> tuple[bool, bool]:
    """Validate one model. Return (ok, key_rejected)."""
    if model.id != FREE_ROUTER_ID:
        current = model_by_id(entries, model.id)
        if current is None or not current.free:
            console.print(
                "[red]The selected model is no longer free or available. "
                "Refresh the catalogue and select again.[/red]"
            )
            return False, False
    if ask:
        try:
            should_test = typer.confirm("Test this model before saving?", default=True)
        except (KeyboardInterrupt, EOFError, typer.Abort):
            return False, False
        if not should_test:
            console.print("[yellow]The model was not tested; nothing was saved.[/yellow]")
            return False, False
    try:
        with console.status(f"Testing {model.id} ..."):
            result = client.validate_model(model.id, entries=entries)
    except AIError as exc:
        console.print(f"[red]Model test failed:[/red] {exc}")
        return False, "key was rejected" in str(exc).lower()
    console.print(
        f"[green]Model test passed.[/green] {result['model']} · "
        f"{result.get('latency_ms', '?')} ms · structured response accepted"
    )
    return True, False


def _key_retry_or_disable(
    existing: AISettings,
    env_path: Path,
    *,
    first_run: bool,
    retries_left: int,
) -> bool:
    console.print(
        "[red]OpenRouter rejected the API key.[/red] Check the key at https://openrouter.ai/keys"
    )
    if retries_left <= 0:
        return _disable_ai(
            env_path, skip_note="The API key was rejected again. Continuing without AI."
        )
    try:
        retry = typer.confirm("Try a different API key? (No = continue without AI)", default=True)
    except (KeyboardInterrupt, EOFError, typer.Abort):
        retry = False
    if not retry:
        return _disable_ai(env_path, skip_note="Continuing without AI.")
    return _configure_ai(existing, env_path, first_run=first_run, retries_left=retries_left - 1)


def _ask_ai_choice(existing: AISettings, *, first_run: bool) -> bool:
    console.print("Would you like to enable AI-powered analysis?")
    console.print("  1. Yes, enable AI.")
    console.print("  2. No, continue without AI.")
    default = "1" if first_run or existing.enabled else "2"
    try:
        answer = typer.prompt("Select 1 or 2", default=default).strip()
    except (KeyboardInterrupt, EOFError, typer.Abort):
        return False
    return answer == "1"


def _configure_ai(
    existing: AISettings,
    env_path: Path,
    *,
    first_run: bool,
    retries_left: int = 1,
) -> bool:
    choice = _ask_ai_choice(existing, first_run=first_run)
    if not choice:
        return _disable_ai(env_path, skip_note="Skipping AI configuration.")

    console.print("Get a key at https://openrouter.ai/keys")
    console.print("Leave the key blank or press Ctrl+C to cancel.")
    key = _ask_key(existing)
    if not key:
        return _disable_ai(env_path, skip_note="No API key was saved.")
    if not key_is_plausible(key):
        return _disable_ai(env_path, skip_note="The API key format was not accepted.")

    entries = _catalogue()
    if entries is None:
        return _disable_ai(
            env_path,
            skip_note="Model discovery is unavailable. Check the network and try later.",
        )
    models = rank_free_models(entries)
    if not models:
        console.print("[yellow]No free model with the required JSON capability was found.[/yellow]")
        return _disable_ai(env_path, skip_note="Continuing without AI.")

    console.print("\n[bold]Model selection[/bold]")
    console.print("1. Automatic selection — Recommended")
    console.print("2. Manually select a free model")
    console.print("3. Skip AI configuration")
    try:
        mode_choice = typer.prompt("Select 1, 2 or 3", default="1").strip()
    except (KeyboardInterrupt, EOFError, typer.Abort):
        return _disable_ai(env_path, skip_note="AI selection cancelled.")
    if mode_choice == "3":
        return _disable_ai(env_path, skip_note="AI selection skipped.")

    client = OpenRouterClient(
        AISettings(enabled=True, api_key=key, model=models[0].id, model_mode="manual")
    )
    selected: FreeModel | None = None
    selection_mode = "auto"
    if mode_choice == "1":
        # Try the best candidates in order. Every candidate must pass the same
        # structured-response check that scan analysis needs.
        key_rejected = False
        for candidate in models[:MAX_AUTO_CANDIDATES]:
            console.print(f"Trying {candidate.name} ...")
            ok, rejected = _validate_choice(client, candidate, entries, ask=False)
            key_rejected = key_rejected or rejected
            if ok:
                selected = candidate
                break
        if selected is None:
            console.print("[yellow]Automatic selection found no working free model.[/yellow]")
            if key_rejected:
                return _key_retry_or_disable(
                    existing, env_path, first_run=first_run, retries_left=retries_left
                )
            selected = _select_manual(models)
            selection_mode = "router" if selected and selected.id == FREE_ROUTER_ID else "manual"
            if selected is None:
                return _disable_ai(env_path, skip_note="AI selection cancelled.")
            refreshed = _catalogue()
            if refreshed is None:
                return _disable_ai(env_path, skip_note="Could not revalidate free pricing.")
            entries = refreshed
            ok, rejected = _validate_choice(client, selected, entries, ask=True)
            if not ok:
                if rejected:
                    return _key_retry_or_disable(
                        existing, env_path, first_run=first_run, retries_left=retries_left
                    )
                return _disable_ai(env_path, skip_note="The selected model was not saved.")
    elif mode_choice == "2":
        selected = _select_manual(models)
        selection_mode = "router" if selected and selected.id == FREE_ROUTER_ID else "manual"
        if selected is None:
            return _disable_ai(env_path, skip_note="AI selection cancelled.")
        # A fresh catalogue read is required before changing the saved model.
        refreshed = _catalogue()
        if refreshed is None:
            return _disable_ai(env_path, skip_note="Could not revalidate free pricing.")
        entries = refreshed
        ok, rejected = _validate_choice(client, selected, entries, ask=True)
        if not ok:
            if rejected:
                return _key_retry_or_disable(
                    existing, env_path, first_run=first_run, retries_left=retries_left
                )
            return _disable_ai(env_path, skip_note="The selected model was not saved.")
    else:
        console.print("[red]Invalid selection.[/red]")
        return _disable_ai(env_path, skip_note="AI selection skipped.")

    if selected is None:
        return _disable_ai(env_path, skip_note="No model was selected.")
    # Final revalidation of the live catalogue happens immediately before the
    # selection is written. A free model yesterday is not assumed free today.
    final_entries = _catalogue()
    if final_entries is None:
        return _disable_ai(env_path, skip_note="Could not revalidate free pricing.")
    if selected.id != FREE_ROUTER_ID:
        current = model_by_id(final_entries, selected.id)
        if current is None or not current.free:
            return _disable_ai(
                env_path,
                skip_note="The selected model is no longer free. Nothing was saved.",
            )
    _save_choice(env_path, key=key, model=selected, mode=selection_mode)
    return True


def configure_ai(
    env_path: Path | None = None,
    *,
    first_run: bool = False,
) -> bool:
    """Run the AI branch. Return True when the user chose a usable path."""
    path = env_path or ENV_PATH
    existing = load_ai_settings(path)
    if existing.enabled and existing.configured and not first_run:
        console.print(
            f"AI is already configured: {existing.model} "
            f"({existing.model_mode} mode). The key is not shown."
        )
        if not typer.confirm("Change the AI configuration?", default=False):
            return True
    try:
        return _configure_ai(existing, path, first_run=first_run)
    except (KeyboardInterrupt, EOFError, typer.Abort):
        console.print("\n[yellow]AI configuration cancelled.[/yellow]")
        return _disable_ai(path, skip_note="Continuing without AI.")


def run_ai_selection(env_path: Path | None = None) -> bool:
    """Public entry point used by ``reconx ai setup``."""
    return configure_ai(env_path=env_path, first_run=False)


def first_run_banner() -> None:
    console.rule("WELCOME TO RECONX")
    console.print("Before we begin, let's configure your environment.\n")


def first_run_ai(env_path: Path | None = None) -> bool:
    first_run_banner()
    return configure_ai(env_path=env_path, first_run=True)


def data_dir_hint() -> str:
    return str(default_data_dir())


def interactive_terminal() -> bool:
    return sys.stdin.isatty()
