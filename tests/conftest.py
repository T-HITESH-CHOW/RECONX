"""Shared fixtures. No network access and no real security tools are needed."""

from __future__ import annotations

import os
import shutil
import socket
import stat
from pathlib import Path

import pytest

from reconx.config.settings import Settings
from reconx.database.session import init_db, reset_engine_cache

FIXTURE_TOOL = Path(__file__).parent / "fixtures" / "fake_tool.py"
TOOL_NAMES = (
    "subfinder",
    "dnsx",
    "httpx",
    "katana",
    "waymore",
    "gowitness",
    "ffuf",
    "nuclei",
)


@pytest.fixture(autouse=True)
def _clean_engine_cache():
    reset_engine_cache()
    yield
    reset_engine_cache()


@pytest.fixture(autouse=True)
def _no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fail loudly if a unit test tries to open a socket."""

    def guard(*_args, **_kwargs):
        raise RuntimeError("network access is not allowed in tests")

    monkeypatch.setattr(socket.socket, "connect", guard, raising=False)
    monkeypatch.setattr(socket.socket, "connect_ex", guard, raising=False)


@pytest.fixture
def fake_bin(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    for name in TOOL_NAMES:
        target = bin_dir / name
        shutil.copy(FIXTURE_TOOL, target)
        target.chmod(target.stat().st_mode | stat.S_IEXEC | stat.S_IXGRP | stat.S_IXOTH)
    monkeypatch.setenv("PATH", f"{bin_dir}{os.pathsep}{os.environ.get('PATH', '')}")
    return bin_dir


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    config = {
        "app": {"workspace": str(tmp_path / "workspace"), "log_level": "WARNING"},
        "database": {"busy_timeout_ms": 5000},
        "execution": {
            "default_timeout": 30,
            "max_concurrency": 2,
            "max_output_bytes": 5_000_000,
            "max_output_lines": 50_000,
            "poll_interval": 0.1,
        },
    }
    instance = Settings.model_validate(config)
    instance.workspace.ensure()
    init_db(instance.database_url, instance.database.busy_timeout_ms)
    return instance


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Run tests from a temporary directory with no .env present."""
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)
    for key in (
        "AI_ENABLED",
        "OPENROUTER_API_KEY",
        "OPENROUTER_MODEL",
        "OPENROUTER_API_KEY_REF",
        "AI_MODEL_MODE",
        "AI_SETUP_COMPLETED",
        "OPENROUTER_BASE_URL",
        "AI_TIMEOUT",
        "AI_MAX_TOKENS",
        "RECONX_CONFIG",
        "RECONX_WORKSPACE",
        "RECONX_DATABASE_URL",
        "RECONX_LOG_LEVEL",
    ):
        monkeypatch.delenv(key, raising=False)
    return work
