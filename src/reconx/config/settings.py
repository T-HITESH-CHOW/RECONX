"""Typed configuration loaded from YAML, .env and environment variables."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from reconx.config.paths import Workspace, default_data_dir, package_config_dir, project_root
from reconx.core.errors import ConfigError
from reconx.utils.redact import redact_text

ENV_PREFIX = "RECONX_"


class AppSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    workspace: Path | None = None
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    log_format: Literal["console", "json"] = "console"


class DatabaseSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str | None = None
    busy_timeout_ms: int = Field(default=30000, ge=1000)


class ExecutionSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    default_timeout: int = Field(default=600, ge=1)
    max_concurrency: int = Field(default=4, ge=1, le=32)
    max_output_bytes: int = Field(default=32 * 1024 * 1024, ge=1024)
    max_output_lines: int = Field(default=200_000, ge=100)
    poll_interval: float = Field(default=0.5, gt=0)


class RateLimitSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    requests_per_second: float = Field(default=5.0, gt=0)


class RetentionSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    artifact_days: int = Field(default=30, ge=0)


class Settings(BaseModel):
    model_config = ConfigDict(extra="forbid")
    app: AppSection = AppSection()
    database: DatabaseSection = DatabaseSection()
    execution: ExecutionSection = ExecutionSection()
    rate_limit: RateLimitSection = RateLimitSection()
    retention: RetentionSection = RetentionSection()

    @property
    def workspace(self) -> Workspace:
        return Workspace(self.app.workspace or default_data_dir())

    @property
    def database_url(self) -> str:
        return self.database.url or f"sqlite:///{self.workspace.db_path}"

    def public_dict(self) -> dict:
        """Serializable view with no secrets."""
        return self.model_dump(mode="json")


def find_config_file(explicit: Path | str | None = None) -> Path | None:
    """Return the config file to use, or None when only defaults exist."""
    if explicit:
        path = Path(explicit).expanduser()
        if not path.is_file():
            raise ConfigError(f"Config file not found: {path}")
        return path
    env_path = os.environ.get(f"{ENV_PREFIX}CONFIG")
    if env_path:
        path = Path(env_path).expanduser()
        if not path.is_file():
            raise ConfigError(f"Config file from {ENV_PREFIX}CONFIG not found: {path}")
        return path
    for candidate in (
        project_root() / "config" / "default.yaml",
        Path.cwd() / "config" / "default.yaml",
    ):
        if candidate.is_file():
            return candidate
    bundled = package_config_dir() / "default.yaml"
    return bundled if bundled.is_file() else None


def _read_yaml(path: Path) -> dict:
    try:
        raw = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ConfigError(f"Cannot read config file {path}: {exc}") from exc
    try:
        data = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ConfigError(f"Invalid YAML in {path}: {exc}") from exc
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError(f"Config file {path} must contain a mapping at the top level")
    return data


def _env_overrides() -> dict:
    overrides: dict = {}
    workspace = os.environ.get(f"{ENV_PREFIX}WORKSPACE")
    if workspace:
        overrides.setdefault("app", {})["workspace"] = workspace
    log_level = os.environ.get(f"{ENV_PREFIX}LOG_LEVEL")
    if log_level:
        overrides.setdefault("app", {})["log_level"] = log_level.upper()
    db_url = os.environ.get(f"{ENV_PREFIX}DATABASE_URL")
    if db_url:
        overrides.setdefault("database", {})["url"] = db_url
    return overrides


def load_settings(config_path: Path | str | None = None) -> Settings:
    """Load settings from YAML plus environment overrides."""
    path = find_config_file(config_path)
    data = _read_yaml(path) if path else {}
    for section, values in _env_overrides().items():
        data.setdefault(section, {}).update(values)
    try:
        return Settings.model_validate(data)
    except ValidationError as exc:
        cleaned = redact_text(str(exc))
        raise ConfigError(f"Invalid configuration: {cleaned}") from exc
