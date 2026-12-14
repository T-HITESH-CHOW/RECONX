"""Version detection must not pick numbers out of compiler warnings."""

from __future__ import annotations

import asyncio
import os

import pytest

from reconx.core.errors import ConfigError
from reconx.core.runner import Runner, ToolSpec, parse_version
from reconx.scope.models import Scope
from reconx.tools.base import ToolContext
from reconx.tools.gowitness import GowitnessAdapter


def test_nuclei_banner_reads_the_engine_version():
    banner = (
        "WARNING: sonic/ast only supports (go1.17~1.26 and amd64 CPU) or "
        "(go1.20~1.26 and arm64 CPU)\n"
        "[INF] Nuclei Engine Version: v3.11.1\n"
    )
    assert parse_version(banner) == "3.11.1"


def test_subfinder_and_ffuf_versions():
    assert parse_version("[INF] Current Version: v2.17.0") == "2.17.0"
    assert parse_version("Fuzz Faster U Fool - v2.3.0") == "2.3.0"
    assert parse_version("no version here") is None


def test_prerelease_suffix_is_kept_for_compatibility_checks():
    assert parse_version("[INF] Current Version: v3.12.0-rc1") == "3.12.0-rc1"
    assert parse_version("katana v1.10.0-beta.2") == "1.10.0-beta.2"


def test_probe_marks_a_tool_optional_when_it_has_no_version_flag(tmp_path, monkeypatch):
    binary = tmp_path / "waymore"
    binary.write_text("#!/bin/sh\necho 'usage: waymore [-h]'\n", encoding="utf-8")
    binary.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}{os.environ.get('PATH', '')}")

    optional = ToolSpec(
        name="waymore", binaries=("waymore",), version_args=("--version",), version_optional=True
    )
    info = asyncio.run(Runner().probe(optional))
    assert info.available is True
    assert info.error is None
    assert info.version is None


def test_gowitness_validate_needs_a_browser(tmp_path, monkeypatch):
    import reconx.tools.gowitness as module

    monkeypatch.setattr(module.shutil, "which", lambda name: None)
    scope = Scope.from_rules(["example.com"])
    ctx = ToolContext("s", "example.com", scope, tmp_path)
    with pytest.raises(ConfigError, match="Chrome"):
        GowitnessAdapter(Runner()).validate(ctx)
