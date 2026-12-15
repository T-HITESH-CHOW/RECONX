"""Tests for the detached dashboard launcher.

The test suite blocks real sockets, so these tests use fakes for the health
probe and for the child process.
"""

from __future__ import annotations

import urllib.error

from reconx.dashboard import launch


class FakeProcess:
    def __init__(self, command):
        self.command = command


def test_dashboard_url_is_loopback():
    assert launch.dashboard_url(8765) == "http://127.0.0.1:8765/"


def test_healthy_is_false_when_the_probe_fails(monkeypatch):
    def refuse(*args, **kwargs):
        raise urllib.error.URLError("refused")

    monkeypatch.setattr(launch.urllib.request, "urlopen", refuse)
    assert launch.healthy(8765) is False


def test_launch_reuses_a_running_server(monkeypatch):
    opened: list[str] = []
    spawned: list[list[str]] = []
    monkeypatch.setattr(launch, "health", lambda port: {"ok": True})
    monkeypatch.setattr(launch.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(launch.subprocess, "Popen", lambda command, **kw: spawned.append(command))

    port, started = launch.launch("scan_test", port=8765, open_browser=True)

    assert (port, started) == (8765, True)
    assert opened == ["http://127.0.0.1:8765/"]
    assert spawned == []


def test_launch_does_not_reuse_a_server_for_another_database(monkeypatch):
    spawned: list[list[str]] = []
    clock = {"t": 0.0}

    def next_time() -> float:
        clock["t"] += 20.0
        return clock["t"]

    monkeypatch.setattr(launch, "health", lambda port: {"ok": True, "instance": "other"})
    monkeypatch.setattr(launch, "free_port", lambda port: 8899)
    monkeypatch.setattr(launch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(launch.time, "monotonic", next_time)
    monkeypatch.setattr(launch, "healthy", lambda port: False)
    monkeypatch.setattr(launch.webbrowser, "open", lambda url: None)
    monkeypatch.setattr(
        launch.subprocess,
        "Popen",
        lambda command, **kw: spawned.append(command) or FakeProcess(command),
    )

    port, started = launch.launch(
        "scan_x", port=8765, open_browser=False, database_url="sqlite:///one.db"
    )

    assert port == 8899
    assert started is False
    assert spawned and "--no-browser" in spawned[0]


def test_launch_passes_the_database_to_the_child(monkeypatch):
    captured: dict = {}
    clock = {"t": 0.0}

    def next_time() -> float:
        clock["t"] += 20.0
        return clock["t"]

    monkeypatch.setattr(launch, "health", lambda port: None)
    monkeypatch.setattr(launch, "free_port", lambda port: 8765)
    monkeypatch.setattr(launch.time, "monotonic", next_time)
    monkeypatch.setattr(launch.time, "sleep", lambda seconds: None)
    monkeypatch.setattr(
        launch.subprocess,
        "Popen",
        lambda command, **kw: captured.update(kw) or FakeProcess(command),
    )

    launch.launch(
        "scan_custom",
        port=8765,
        open_browser=False,
        database_url="sqlite:////tmp/custom/reconx.db",
    )

    assert captured["env"]["RECONX_DATABASE_URL"] == "sqlite:////tmp/custom/reconx.db"


def test_launch_starts_a_child_and_skips_the_browser(monkeypatch):
    opened: list[str] = []
    spawned: list[list[str]] = []
    health = {"calls": 0}

    def health_after_start(port):
        health["calls"] += 1
        return {"ok": True} if health["calls"] > 1 else None

    monkeypatch.setattr(launch, "health", health_after_start)
    monkeypatch.setattr(launch, "free_port", lambda port: 8873)
    monkeypatch.setattr(launch.webbrowser, "open", lambda url: opened.append(url))
    monkeypatch.setattr(
        launch.subprocess,
        "Popen",
        lambda command, **kw: spawned.append(command) or FakeProcess(command),
    )

    port, started = launch.launch("scan_abc", port=8765, open_browser=False)

    assert (port, started) == (8873, True)
    assert opened == []
    assert spawned[0][-2:] == ["--scan", "scan_abc"]
    assert "--no-browser" in spawned[0]
