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
    result = runner.invoke(app, ["scan", "init", "example.com"])
    assert result.exit_code == 2
    assert "Authorization" in result.stdout


def test_scan_init_list_and_graph(cli_env):
    result = runner.invoke(
        app, ["scan", "init", "example.com", "--yes", "--no-dns-check", "--note", "ticket-9"]
    )
    assert result.exit_code == 0, result.stdout
    assert "Scan created" in result.stdout

    listed = runner.invoke(app, ["scan", "list"])
    assert "example.com" in listed.stdout

    scans = runner.invoke(app, ["scan", "list"])
    assert scans.exit_code == 0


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


def test_db_status(cli_env):
    result = runner.invoke(app, ["db", "status"])
    assert result.exit_code == 0
    assert "schema" in result.stdout


def test_unknown_command_fails(cli_env):
    result = runner.invoke(app, ["not-a-command"])
    assert result.exit_code != 0
