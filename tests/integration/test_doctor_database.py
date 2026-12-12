"""Doctor behaviour for every database state.

Doctor must never create or change a database. These tests cover a fresh
install, a healthy database, a corrupted file, an inaccessible file, a
directory in place of the file and a schema that is behind the migrations.
"""

from __future__ import annotations

import asyncio
import os
import sqlite3
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reconx.cli.app import app
from reconx.cli.doctor import FAIL, PASS, WARNING, run_doctor
from reconx.config.settings import Settings
from reconx.database.session import init_db, reset_engine_cache


def make_settings(tmp_path: Path) -> Settings:
    settings = Settings.model_validate({"app": {"workspace": str(tmp_path / "ws")}})
    settings.workspace.ensure()
    return settings


def database_check(settings: Settings):
    checks = asyncio.run(run_doctor(settings))
    return next(check for check in checks if check.name == "database"), checks


@pytest.fixture(autouse=True)
def clear_engines():
    reset_engine_cache()
    yield
    reset_engine_cache()


def test_fresh_install_warns_and_creates_nothing(tmp_path):
    settings = make_settings(tmp_path)
    check, checks = database_check(settings)
    assert check.status == WARNING
    assert "not initialized" in check.detail
    assert "db init" in check.hint
    assert not settings.workspace.db_path.exists(), "doctor must not create the database"
    assert not any(item.failed for item in checks)


def test_healthy_database_passes(tmp_path):
    settings = make_settings(tmp_path)
    init_db(settings.database_url)
    check, _ = database_check(settings)
    assert check.status == PASS


def test_corrupted_database_fails(tmp_path):
    settings = make_settings(tmp_path)
    settings.workspace.db_path.write_bytes(b"this is not a sqlite database" * 100)
    check, checks = database_check(settings)
    assert check.status == FAIL
    assert check.hint
    assert any(item.failed for item in checks)


def test_directory_in_place_of_database_fails(tmp_path):
    settings = make_settings(tmp_path)
    settings.workspace.db_path.mkdir(parents=True)
    check, _ = database_check(settings)
    assert check.status == FAIL
    assert "directory" in check.detail


def test_schema_behind_head_warns(tmp_path):
    settings = make_settings(tmp_path)
    init_db(settings.database_url)
    with sqlite3.connect(settings.workspace.db_path) as connection:
        connection.execute("UPDATE alembic_version SET version_num = 'deadbeef0000'")
        connection.commit()
    reset_engine_cache()
    check, checks = database_check(settings)
    assert check.status == WARNING
    assert "!=" in check.detail
    assert not any(item.failed for item in checks)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read any file")
def test_inaccessible_database_fails(tmp_path):
    settings = make_settings(tmp_path)
    init_db(settings.database_url)
    reset_engine_cache()
    path = settings.workspace.db_path
    path.chmod(0o000)
    try:
        check, _ = database_check(settings)
    finally:
        path.chmod(0o600)
    assert check.status == FAIL


def test_cli_exit_code_on_fresh_install_is_zero(tmp_path, monkeypatch):
    workspace = tmp_path / "fresh"
    monkeypatch.setenv("RECONX_WORKSPACE", str(workspace))
    result = CliRunner().invoke(app, ["doctor"])
    assert result.exit_code == 0, result.stdout
    assert not (workspace / "reconx.db").exists()


def test_cli_exit_code_on_corrupted_database_is_one(tmp_path, monkeypatch):
    workspace = tmp_path / "broken"
    workspace.mkdir(parents=True)
    (workspace / "reconx.db").write_bytes(b"not a database")
    monkeypatch.setenv("RECONX_WORKSPACE", str(workspace))
    result = CliRunner().invoke(app, ["doctor"])
    assert result.exit_code == 1
    assert "FAIL" in result.stdout


def test_setup_initializes_database(tmp_path, monkeypatch):
    from typer.testing import CliRunner as Runner

    workspace = tmp_path / "setup"
    monkeypatch.setenv("RECONX_WORKSPACE", str(workspace))
    result = Runner().invoke(app, ["setup", "--non-interactive"])
    assert result.exit_code == 0, result.stdout
    assert (workspace / "reconx.db").is_file()


def test_setup_keeps_healthy_database_and_data(tmp_path, monkeypatch):
    from typer.testing import CliRunner as Runner

    from reconx.database import repositories as repo

    workspace = tmp_path / "keep"
    settings = Settings.model_validate({"app": {"workspace": str(workspace)}})
    settings.workspace.ensure()
    init_db(settings.database_url)
    scan = repo.create_scan(
        settings.database_url,
        target="example.com",
        target_type="domain",
        scope={},
        authorization_note="keep me",
    )

    monkeypatch.setenv("RECONX_WORKSPACE", str(workspace))
    result = Runner().invoke(app, ["setup", "--non-interactive"])
    assert result.exit_code == 0, result.stdout
    assert repo.find_scan(settings.database_url, scan.id) is not None


def test_setup_refuses_to_overwrite_a_corrupted_database(tmp_path, monkeypatch):
    from typer.testing import CliRunner as Runner

    workspace = tmp_path / "broken-setup"
    workspace.mkdir(parents=True)
    db_path = workspace / "reconx.db"
    marker = b"not a database, do not destroy"
    db_path.write_bytes(marker)

    monkeypatch.setenv("RECONX_WORKSPACE", str(workspace))
    result = Runner().invoke(app, ["setup", "--non-interactive"])
    assert result.exit_code == 1
    assert db_path.read_bytes() == marker, "setup must not overwrite an existing file"
