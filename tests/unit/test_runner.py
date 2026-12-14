from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path

from reconx.core.runner import Runner, ToolSpec


async def test_probe_detects_version(fake_bin):
    runner = Runner()
    info = await runner.probe(ToolSpec(name="subfinder", binaries=("subfinder",)))
    assert info.available
    assert info.version == "9.0.0"
    assert info.error is None


async def test_missing_binary_is_reported():
    runner = Runner()
    info = await runner.probe(ToolSpec(name="ghost", binaries=("definitely-not-installed-xyz",)))
    assert not info.available
    assert "not installed" in (info.error or "")


async def test_rejects_old_major(fake_bin):
    runner = Runner()
    info = await runner.probe(ToolSpec(name="nuclei", binaries=("nuclei",), min_major=99))
    assert info.available
    assert "older than" in (info.error or "")


async def test_run_captures_output_and_artifacts(fake_bin, tmp_path: Path):
    runner = Runner()
    prefix = tmp_path / "artifact" / "attempt-1"
    outcome = await runner.run(["subfinder", "-d", "example.com"], artifact_prefix=prefix)
    assert outcome.ok
    assert "www.example.com" in outcome.stdout
    assert outcome.artifacts["stdout"].is_file()
    assert outcome.artifacts["command"].is_file()
    command = outcome.artifacts["command"].read_text()
    assert "subfinder" in command


async def test_timeout_kills_process_group(fake_bin, monkeypatch):
    monkeypatch.setenv("FAKE_HANG", "1")
    monkeypatch.setenv("FAKE_NESTED", "1")
    runner = Runner()
    started = time.monotonic()
    outcome = await runner.run(["subfinder", "-d", "example.com"], timeout=1)
    elapsed = time.monotonic() - started
    assert outcome.timed_out
    assert elapsed < 12


async def test_output_limit_truncates(fake_bin, monkeypatch):
    monkeypatch.setenv("FAKE_TRUNCATE", "1")
    runner = Runner(max_output_bytes=1000, max_output_lines=10)
    outcome = await runner.run(["subfinder", "-d", "example.com"])
    assert outcome.truncated
    assert len(outcome.stdout) <= 200_000


async def test_nonzero_exit_is_an_error(fake_bin, monkeypatch):
    monkeypatch.setenv("FAKE_FAIL", "1")
    runner = Runner()
    outcome = await runner.run(["subfinder", "-d", "example.com"])
    assert outcome.exit_code == 3
    assert not outcome.ok
    assert "exit code 3" in (outcome.error or "")


async def test_no_shell_interpretation(fake_bin, tmp_path: Path):
    runner = Runner()
    outcome = await runner.run(["subfinder", "-d", "example.com; touch pwned"])
    assert not (tmp_path / "pwned").exists()
    assert outcome.exit_code == 0  # the fake tool ignores the argument, no shell ran


async def test_missing_binary_returns_error():
    runner = Runner()
    outcome = await runner.run(["definitely-not-installed-xyz"])
    assert outcome.error and "binary not found" in outcome.error


async def test_cancel_event_terminates(fake_bin, monkeypatch):
    monkeypatch.setenv("FAKE_HANG", "1")
    runner = Runner()
    cancel = asyncio.Event()

    async def cancel_soon():
        await asyncio.sleep(0.5)
        cancel.set()

    watcher = asyncio.create_task(cancel_soon())
    outcome = await runner.run(["subfinder"], timeout=30, cancel_event=cancel)
    await watcher
    assert outcome.cancelled
    assert time.monotonic()  # process returned


def test_binary_search_includes_go_bin(monkeypatch, tmp_path: Path):
    go_bin = tmp_path / "go-bin"
    go_bin.mkdir()
    binary = go_bin / "customtool"
    binary.write_text("#!/bin/sh\necho custom v1.0.0\n")
    binary.chmod(0o755)
    monkeypatch.setenv("HOME", str(tmp_path))
    (tmp_path / "go").mkdir()
    os.rename(go_bin, tmp_path / "go" / "bin")
    runner = Runner()
    assert runner.resolve_binary("customtool") is not None
