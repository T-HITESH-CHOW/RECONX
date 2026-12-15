from __future__ import annotations

import json
from pathlib import Path

import pytest
from typer.testing import CliRunner

from reconx.cli.app import app

runner = CliRunner()


@pytest.fixture
def cli_env(tmp_path: Path, monkeypatch, settings):
    config = tmp_path / "config.yaml"
    config.write_text(
        json.dumps(
            {
                "app": {"workspace": str(settings.app.workspace), "log_level": "WARNING"},
                "execution": {"default_timeout": 20},
            }
        )
        if False
        else f"app:\n  workspace: {settings.app.workspace}\n  log_level: WARNING\nexecution:\n  default_timeout: 20\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("RECONX_CONFIG", str(config))
    monkeypatch.chdir(tmp_path)
    for key in ("AI_ENABLED", "OPENROUTER_API_KEY", "OPENROUTER_MODEL"):
        monkeypatch.delenv(key, raising=False)
    return config


def test_version():
    result = runner.invoke(app, ["--version"])
    assert result.exit_code == 0
    assert "RECONX" in result.stdout


def test_config_show_has_no_secrets(cli_env, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-a-secret-value")
    result = runner.invoke(app, ["config", "show"])
    assert result.exit_code == 0
    assert "test-key-not-a-secret-value" not in result.stdout


def test_doctor_runs(cli_env):
    result = runner.invoke(app, ["doctor"])
    assert "PASS" in result.stdout
    assert result.exit_code in (0, 1)


def test_scan_init_requires_confirmation(cli_env):
    result = runner.invoke(app, ["scans", "init", "example.com"])
    assert result.exit_code == 2
    assert "Authorization" in result.stdout


def test_scan_command_requires_confirmation(cli_env):
    result = runner.invoke(app, ["scan", "example.com"])
    assert result.exit_code == 2
    assert "Authorization" in result.stdout


def test_private_target_requires_allow_private(cli_env):
    init = runner.invoke(app, ["scans", "init", "127.0.0.1", "--yes"])
    assert init.exit_code == 2
    assert "Private" in init.stdout
    scan = runner.invoke(app, ["scan", "http://127.0.0.1:19001", "--yes"])
    assert scan.exit_code == 2
    assert "Private" in scan.stdout


def test_scan_init_list_and_graph(cli_env):
    result = runner.invoke(
        app, ["scans", "init", "example.com", "--yes", "--no-dns-check", "--note", "ticket-9"]
    )
    assert result.exit_code == 0, result.stdout
    assert "Scan created" in result.stdout

    listed = runner.invoke(app, ["scans", "list"])
    assert "example.com" in listed.stdout

    history = runner.invoke(app, ["history"])
    assert history.exit_code == 0
    assert "example.com" in history.stdout

    reports = runner.invoke(app, ["report"])
    assert reports.exit_code == 0, reports.stdout
    assert "markdown:" in reports.stdout
    assert "html:" in reports.stdout
    assert "json:" in reports.stdout


def test_history_empty(cli_env):
    result = runner.invoke(app, ["history"])
    assert result.exit_code == 0
    assert "No scans yet" in result.stdout


def test_report_without_scans_fails(cli_env):
    result = runner.invoke(app, ["report"])
    assert result.exit_code == 2
    assert "No scans" in result.stdout


def test_stop_without_running_scan(cli_env):
    result = runner.invoke(app, ["stop"])
    assert result.exit_code == 2
    assert "No running scans" in result.stdout


def test_scan_rejects_out_of_scope_target(cli_env, monkeypatch):
    monkeypatch.setenv("OPENROUTER_API_KEY", "")
    result = runner.invoke(app, ["scan", "not a valid target", "--yes"])
    assert result.exit_code in (1, 2)


def test_graph_and_report_for_missing_scan(cli_env):
    result = runner.invoke(app, ["graph", "show", "scan_missing"])
    assert result.exit_code == 2


def test_tools_list(cli_env):
    result = runner.invoke(app, ["tools", "list"])
    assert result.exit_code == 0
    assert "subfinder" in result.stdout


def test_ai_status(cli_env):
    result = runner.invoke(app, ["ai", "status"])
    assert result.exit_code == 0
    assert '"enabled"' in result.stdout


def test_ai_test_without_key_is_clear(cli_env):
    result = runner.invoke(app, ["ai", "test"])
    assert result.exit_code == 2
    assert "not configured" in result.stdout
    assert "OPENROUTER_API_KEY" not in result.stdout


def test_db_status(cli_env):
    result = runner.invoke(app, ["db", "status"])
    assert result.exit_code == 0
    assert "schema" in result.stdout


def test_unknown_command_fails(cli_env):
    result = runner.invoke(app, ["not-a-command"])
    assert result.exit_code != 0


def test_stop_cancels_active_scan(cli_env, settings):
    from reconx.core.enums import ScanStatus
    from reconx.database import repositories as repo
    from reconx.scope.models import Scope

    scope = Scope.from_rules(["example.com"], allow_private=True)
    scan = repo.create_scan(
        settings.database_url, target="example.com", target_type="domain", scope=scope.to_dict()
    )
    repo.set_scan_status(settings.database_url, scan.id, ScanStatus.RUNNING)
    result = runner.invoke(app, ["stop"])
    assert result.exit_code == 0, result.stdout
    assert repo.get_scan(settings.database_url, scan.id).status == ScanStatus.CANCELLED
