from __future__ import annotations

import asyncio
import os

import pytest

from reconx.cli.doctor import FAIL, PASS, WARNING, run_doctor


@pytest.mark.usefixtures("fake_bin")
def test_doctor_all_checks_present(settings):
    checks = asyncio.run(run_doctor(settings))
    names = {check.name for check in checks}
    assert {"python", "dependencies", "workspace", "database", "ai", "tui"} <= names
    for check in checks:
        assert check.status in {PASS, WARNING, FAIL, "OPTIONAL"}
    assert not any(check.failed for check in checks)
    tool = next(check for check in checks if check.name.startswith("tool:"))
    assert tool.installed
    assert tool.latest.startswith("v")
    assert tool.compatibility


def test_doctor_warns_before_first_migration(tmp_path):
    """A fresh install has no database yet; that is a warning, not a failure."""
    from reconx.config.settings import Settings

    settings = Settings.model_validate({"app": {"workspace": str(tmp_path / "empty")}})
    settings.workspace.ensure()
    checks = asyncio.run(run_doctor(settings))
    database = next(check for check in checks if check.name == "database")
    assert database.status == WARNING
    assert "db init" in database.hint
    assert not any(check.failed for check in checks)


def test_doctor_fails_for_empty_schema_file(tmp_path):
    from reconx.config.settings import Settings

    settings = Settings.model_validate({"app": {"workspace": str(tmp_path / "broken")}})
    settings.workspace.ensure()
    settings.workspace.db_path.write_bytes(b"")
    checks = asyncio.run(run_doctor(settings))
    database = next(check for check in checks if check.name == "database")
    assert database.status == FAIL
    assert database.hint


def test_doctor_warns_for_missing_tools(settings):
    checks = asyncio.run(run_doctor(settings))
    tool_checks = [check for check in checks if check.name.startswith("tool:")]
    assert tool_checks
    assert all(check.status in {WARNING, "OPTIONAL", PASS} for check in tool_checks)
    assert any(check.status == WARNING for check in tool_checks)


@pytest.mark.skipif(os.name == "nt", reason="POSIX shell fixture")
def test_unreadable_tool_version_is_a_warning(settings, fake_bin):
    """A present tool without a version banner must not fail doctor."""
    broken = fake_bin / "httpx"
    broken.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    broken.chmod(0o755)
    checks = asyncio.run(run_doctor(settings))
    httpx_check = next(check for check in checks if check.name == "tool:httpx")
    assert httpx_check.status == WARNING
    assert "version detection failed" in httpx_check.compatibility
    assert not any(check.failed for check in checks)
