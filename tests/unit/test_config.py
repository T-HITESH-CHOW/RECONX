from __future__ import annotations

from pathlib import Path

import pytest

from reconx.config.paths import Workspace, default_data_dir, project_root
from reconx.config.settings import load_settings
from reconx.core.errors import ConfigError


def test_defaults_load(isolated_env: Path):
    settings = load_settings()
    assert settings.execution.default_timeout == 600
    assert settings.execution.max_concurrency == 4
    assert settings.app.log_level == "INFO"
    assert settings.workspace.root.name == "reconx" or settings.app.workspace is None


def test_bundled_and_root_config_match(isolated_env: Path):
    root_file = project_root() / "config" / "default.yaml"
    bundled = Path(__file__).resolve().parents[2] / "src" / "reconx" / "config" / "default.yaml"
    assert root_file.read_text() == bundled.read_text()


def test_yaml_override(tmp_path: Path, isolated_env: Path):
    config = tmp_path / "custom.yaml"
    config.write_text(
        "app:\n  log_level: DEBUG\nexecution:\n  default_timeout: 42\n", encoding="utf-8"
    )
    settings = load_settings(config)
    assert settings.app.log_level == "DEBUG"
    assert settings.execution.default_timeout == 42
    assert settings.execution.max_concurrency == 4


def test_invalid_yaml_is_reported(tmp_path: Path, isolated_env: Path):
    config = tmp_path / "bad.yaml"
    config.write_text("app: [unclosed\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(config)


def test_unknown_key_is_rejected(tmp_path: Path, isolated_env: Path):
    config = tmp_path / "bad.yaml"
    config.write_text("app:\n  loglevel: DEBUG\n", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_settings(config)


def test_env_override(tmp_path: Path, isolated_env: Path, monkeypatch):
    config = tmp_path / "c.yaml"
    config.write_text("app:\n  log_level: INFO\n", encoding="utf-8")
    monkeypatch.setenv("RECONX_LOG_LEVEL", "warning")
    monkeypatch.setenv("RECONX_WORKSPACE", str(tmp_path / "ws"))
    settings = load_settings(config)
    assert settings.app.log_level == "WARNING"
    assert settings.workspace.root == (tmp_path / "ws").resolve()


def test_missing_explicit_config():
    with pytest.raises(ConfigError):
        load_settings("/nonexistent/reconx.yaml")


def test_workspace_layout(tmp_path: Path):
    workspace = Workspace(tmp_path / "ws").ensure()
    assert workspace.is_writable()
    for name in ("artifacts", "screenshots", "reports", "logs", "tmp"):
        assert (workspace.root / name).is_dir()
    assert workspace.db_path.name == "reconx.db"


def test_env_example_has_no_secret():
    env_example = (project_root() / ".env.example").read_text(encoding="utf-8")
    assert "OPENROUTER_API_KEY=\n" in env_example
    assert "sk-or-" not in env_example


def test_default_data_dir_is_absolute():
    assert default_data_dir().is_absolute()
