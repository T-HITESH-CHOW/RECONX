"""The offline demo must work with no network and no real tools."""

from __future__ import annotations

from pathlib import Path

from typer.testing import CliRunner

from reconx.cli.app import app
from reconx.demo import demo_ok, run_demo


def test_demo_runs_offline_with_fixture_tools(tmp_path: Path):
    result = run_demo(tmp_path / "demo")
    assert demo_ok(result)
    assert result["status"] == "completed"
    assert result["synthetic"] is True
    assert result["counts"]["assets"] > 0
    assert result["counts"]["endpoints"] > 0
    assert result["counts"]["events"] > 0
    assert "subfinder" in result["execution_graph"]
    assert "www.example.com" in result["surface_graph"]
    assert result["reports"]["markdown"].is_file()
    assert result["reports"]["html"].is_file()
    assert (tmp_path / "demo" / "workspace" / "reconx.db").is_file()


def test_demo_cli_command(tmp_path: Path):
    runner = CliRunner()
    result = runner.invoke(app, ["demo", "--workspace", str(tmp_path / "cli-demo")])
    assert result.exit_code == 0, result.stdout
    assert "Offline demo" in result.stdout
    assert "synthetic" in result.stdout


def test_demo_does_not_touch_other_workspaces(tmp_path: Path):
    first = run_demo(tmp_path / "a")
    second = run_demo(tmp_path / "b")
    assert first["scan_id"] != second["scan_id"]
    assert first["workspace"] != second["workspace"]
