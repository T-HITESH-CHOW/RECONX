"""Version policy, detection and registry integration tests.

These tests use the checked-in fake binaries. They are fixture tests, not live
tool integration tests.
"""

from __future__ import annotations

import asyncio
import os

import pytest

from reconx.core.runner import Runner
from reconx.tools.compatibility import (
    TOOL_COMPATIBILITY,
    CompatibilityStatus,
    evaluate,
    version_tuple,
)
from reconx.tools.registry import ToolRegistry, ToolSettings


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1.2.3", (1, 2, 3)),
        ("v2.17.0", (2, 17, 0)),
        ("waymore v8.9", (8, 9, 0)),
        ("no version", None),
        ("", None),
    ],
)
def test_version_tuple(value, expected):
    assert version_tuple(value) == expected


def test_latest_stable_is_compatible():
    compatibility = TOOL_COMPATIBILITY["subfinder"]
    result = evaluate(compatibility, available=True, version="2.17.0")
    assert result.status == CompatibilityStatus.COMPATIBLE
    assert result.usable


def test_older_supported_version_is_outdated_not_silent():
    compatibility = TOOL_COMPATIBILITY["subfinder"]
    result = evaluate(compatibility, available=True, version="2.10.0")
    assert result.status == CompatibilityStatus.OUTDATED
    assert "2.17.0" in result.upgrade
    assert result.usable


def test_version_below_minimum_is_unsupported():
    compatibility = TOOL_COMPATIBILITY["subfinder"]
    result = evaluate(compatibility, available=True, version="2.0.0")
    assert result.status == CompatibilityStatus.UNSUPPORTED
    assert not result.usable


def test_missing_tool_is_not_installed():
    result = evaluate(TOOL_COMPATIBILITY["katana"], available=False, version=None)
    assert result.status == CompatibilityStatus.MISSING
    assert not result.usable


def test_invalid_version_string_fails_detection():
    result = evaluate(TOOL_COMPATIBILITY["nuclei"], available=True, version=None)
    assert result.status == CompatibilityStatus.DETECTION_FAILED


def test_optional_tool_without_version_reports_detection_failure():
    result = evaluate(
        TOOL_COMPATIBILITY["waymore"],
        available=True,
        version=None,
        version_optional=True,
    )
    assert result.status == CompatibilityStatus.DETECTION_FAILED
    assert result.usable


def test_newer_untested_version_warns():
    result = evaluate(TOOL_COMPATIBILITY["subfinder"], available=True, version="2.18.0")
    assert result.status == CompatibilityStatus.COMPATIBLE_WARNING
    assert result.usable


def test_prerelease_warns():
    result = evaluate(TOOL_COMPATIBILITY["nuclei"], available=True, version="3.12.0-rc1")
    assert result.status == CompatibilityStatus.COMPATIBLE_WARNING


def _fake_binary(tmp_path, name: str, banner: str):
    path = tmp_path / name
    path.write_text(f"#!/bin/sh\necho '{banner}'\n", encoding="utf-8")
    path.chmod(0o755)
    return path


def test_registry_annotates_detected_version_and_latest(tmp_path, monkeypatch):
    _fake_binary(tmp_path, "subfinder", "[INF] Current Version: v2.17.0")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}/usr/bin{os.pathsep}/bin")
    info = asyncio.run(ToolRegistry(Runner()).probe("subfinder"))
    assert info.version == "2.17.0"
    assert info.compatibility == "compatible"
    assert info.latest_stable == "2.17.0"
    assert info.minimum_supported == "2.6.0"
    assert info.error is None


def test_registry_blocks_unsupported_version(tmp_path, monkeypatch):
    _fake_binary(tmp_path, "subfinder", "[INF] Current Version: v2.0.0")
    monkeypatch.setenv("PATH", f"{tmp_path}{os.pathsep}/usr/bin{os.pathsep}/bin")
    info = asyncio.run(ToolRegistry(Runner()).probe("subfinder"))
    assert info.compatibility == "unsupported"
    assert info.error
    assert "2.6.0" in info.error


def test_registry_reports_missing_binary(tmp_path, monkeypatch):
    monkeypatch.setattr(Runner, "resolve_binary", lambda self, spec: None)
    settings = {"katana": ToolSettings({"binary": str(tmp_path / "absent-katana")})}
    info = asyncio.run(ToolRegistry(Runner(), settings).probe("katana"))
    assert info.available is False
    assert info.compatibility == "missing"
    assert info.latest_stable == "1.9.0"
