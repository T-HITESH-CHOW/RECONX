"""TUI smoke test: the app composes and shows real database rows."""

from __future__ import annotations

import asyncio

import pytest
from textual.widgets import DataTable

from reconx.database import repositories as repo
from reconx.scope.models import Scope
from reconx.tui.app import ReconxApp


@pytest.mark.usefixtures("fake_bin")
def test_tui_starts_and_reads_database(settings):
    scope = Scope.from_rules(["example.com"])
    scan = repo.create_scan(settings.database_url, "example.com", "domain", scope.to_dict())
    repo.upsert_asset(settings.database_url, scan.id, "subdomain", "www.example.com")
    repo.set_scan_status(settings.database_url, scan.id, "completed")

    async def scenario() -> None:
        app = ReconxApp(settings)
        async with app.run_test(size=(120, 40)) as pilot:
            await pilot.pause()
            table = app.query_one("#scans-table")
            assert table.row_count == 1
            assert app.current_scan_id == scan.id
            await pilot.press("r")
            await pilot.pause()

    asyncio.run(scenario())


@pytest.mark.parametrize("size", [(80, 24), (100, 30), (120, 40), (160, 50)])
@pytest.mark.usefixtures("fake_bin")
def test_tui_layout_at_supported_sizes(settings, size):
    scope = Scope.from_rules(["example.com"])
    scan = repo.create_scan(
        settings.database_url, "a-very-long-target-name.example.com", "domain", scope.to_dict()
    )
    repo.upsert_asset(settings.database_url, scan.id, "subdomain", "www.example.com")
    repo.upsert_workflow_node(
        settings.database_url,
        scan.id,
        f"subfinder@{scan.id}",
        label="subfinder-with-a-very-long-name",
        kind="tool",
        status="completed",
    )
    repo.set_scan_status(settings.database_url, scan.id, "completed")

    async def scenario() -> None:
        app = ReconxApp(settings)
        async with app.run_test(size=size) as pilot:
            await pilot.pause()
            app.action_show("pipeline")
            await pilot.pause()
            table = app.query_one("#pipeline-table", DataTable)
            assert next(iter(table.columns.values())).width == 18
            assert table.row_count >= 1
            nav_text = app.query_one("#nav").render().plain
            assert "Settings" in nav_text and app.query_one("#nav").size.height >= 2
            app.action_show("results")
            await pilot.pause()
            app.action_show("history")
            await pilot.pause()

    asyncio.run(scenario())


def test_tui_restores_a_running_scan(settings):
    scope = Scope.from_rules(["example.com"])
    finished = repo.create_scan(settings.database_url, "example.com", "domain", scope.to_dict())
    repo.set_scan_status(settings.database_url, finished.id, "completed")
    running = repo.create_scan(settings.database_url, "lab.example.com", "domain", scope.to_dict())
    repo.set_scan_status(settings.database_url, running.id, "running")

    async def scenario() -> None:
        app = ReconxApp(settings)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert app.current_scan_id == running.id

    asyncio.run(scenario())


def test_tui_handles_empty_database(settings):
    async def scenario() -> None:
        app = ReconxApp(settings)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert app.query_one("#scans-table").row_count == 0

    asyncio.run(scenario())
