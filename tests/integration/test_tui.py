"""TUI smoke test: the app composes and shows real database rows."""

from __future__ import annotations

import asyncio

import pytest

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


def test_tui_handles_empty_database(settings):
    async def scenario() -> None:
        app = ReconxApp(settings)
        async with app.run_test(size=(100, 30)) as pilot:
            await pilot.pause()
            assert app.query_one("#scans-table").row_count == 0

    asyncio.run(scenario())
